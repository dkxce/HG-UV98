#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PIN-патч прошивки Lanchonlh HG-UV98 (V1.1, дамп 507 904 байт).

При включении рация показывает экран "PIN" и не запускается, пока не введён
правильный код с клавиатуры.  Код (4-6 цифр) задаётся при запуске этого скрипта
и зашивается в образ.

Как это устроено:
  * в свободную область флеша 0x0804A000 (файл 0x46000) кладётся payload 3056 Б;
  * в загрузочной сцене инструкция по адресу 0x0801B7A8 заменяется на
    "b.w 0x0804A000"; payload отрисовывает экран, ждёт код, затем выполняет
    вытесненную инструкцию и возвращается в 0x0801B7AC.

Примеры:
    python patch_password.py dump.bin
    python patch_password.py dump.bin --pin 1234 -o locked.bin
    python patch_password.py locked.bin --check

Откат: залить исходный дамп тем же способом (IAP "Download Image").
"""

import argparse
import base64
import hashlib
import re
import sys
from pathlib import Path

IMAGE_SIZE = 0x7C000          # 507 904 байта
APP_BASE = 0x08004000

HOOK_ADDR = 0x0801B7A8        # "adds.w r7, r5, #0x142" в загрузочной сцене
HOOK_ORIG = bytes.fromhex("15f5a177")
HOOK_NEW = bytes.fromhex("2ef02abc")   # b.w 0x0804A000 (проверено дизассемблером)

PAYLOAD_ADDR = 0x0804A000
PAYLOAD_OFF = PAYLOAD_ADDR - APP_BASE          # 0x46000
FREE_FROM = 0x45B50                            # первый байт стёртой области
PIN_MAGIC = b"PWN1"

PAYLOAD_MD5 = "295c6379785475527d7795323122dc89"

PAYLOAD_HEX = (
    "2de90f5081b000f005fa01b0bde80f5005f5a177d1f7cabb80b582b000af0346fb80fb881b0a9bb2dbb2064a18469047"
    "fb88dbb2034a1846904700bf0837bd4680bd00bf75ba0108b0b584b000af0446084611461a462346fb800346bb800b46"
    "7b8013463b807b883a8802fb03f3fb60144b02221a60fa883b8813449bb2013b9cb2ba887b8813449bb2013b9bb2b988"
    "f8880d4d2246a8470c4b2c20984706e03b8c1846fff7b8fffb68013bfb60fb68002bf5d1064b02221a6000bf1037bd46"
    "b0bd00bf14100140b1b9010853ba010810100140b0b588b000afba601a460346fb810b46bb811346fb800023fb7702e0"
    "fb7f0133fb77fb7fba6813441b78002bf6d1fb7f002b6ad0374b02221a60fb890f339cb2fb7f9bb2db009ab2bb891344"
    "9bb2013b9bb2b989f889304d2246a8472f4b2c20984700233b7749e03b7f072b01d8002300e00823bb763b7f03f00703"
    "7b760023bb7734e0bb7fba6813441b78fb76fb7e1f2b02d9fb7e7e2b01d92023fb76fb7e9bb2203b9bb21a01bb7e1344"
    "1c4a13447b6100237b7714e07b7f7a6913441b781a467b7e42fa03f303f00103002b01d0fb8800e03b8e1846fff734ff"
    "7b7f01337b777b7f072be7d9bb7f0133bb77ba7ffb7f9a42c6d33b7f01333b773b7f0f2bb2d9084b02221a6000e000bf"
    "2037bd46b0bd00bf14100140b1b9010853ba0108f0a504081010014080b586b002af0346fb710023fb730ee0fa7bfb79"
    "9a4201d22a2200e02022fb7b10333b4403f8082cfb7b0133fb73fb7b052bedd90023bb7307f10802002300934ff6ff73"
    "38214420fff746ff00bf1037bd4680bd80b582b002af002300938023a02200210020fff7f1fe002300934ff478430d4a"
    "1c211820fff72eff002300934ff6e073094a2c213020fff725ff0023009348f21043064a16216c20fff71cff00bfbd46"
    "80bd00bfa0a50408b0a50408bca5040880b582b002af002300934ff47843044a18215820fff706ff00bfbd4680bd00bf"
    "cca5040880b582b002af002300931023702218215820fff7affe00bfbd4680bd80b483b000af00237b6002e07b680133"
    "7b607b6844f61f629342f7d900bf00bf0c37bd4680bc704780b582b000af1a4b1b78dbb2012b02d1174b00221a70174b"
    "98470346fb71164b1b78dbb2012b05d1fb7903f00703134ad35c19e0124b1b78dbb2012b05d1fb7903f007030f4ad35c"
    "0ee00f4b1b78dbb2012b08d1fb79022b03d8fb790b4ad35c02e0ff2300e0ff2318460837bd4680bd655100209b810208"
    "60510020dca5040861510020e4a5040862510020eca5040890b585b002af4ff420430193144b0093144ca02380220021"
    "0020a04700237b6002e07b6801337b60fff7a2ff0346ff2b03d17b680c4a9342f3d900237b6002e07b6801337b60fff7"
    "93ff0346ff2b03d07b68054a9342f3d900bf0c37bd4690bd304100081dd30108ff083d0090b587b002af5b4b1b79bb71"
    "0023fb7300233b73bb79032b40f2a880bb79062b00f2a480544b1b6803f00103002b01d1524b9847fff702ff0020fff7"
    "d5feff237b7305e0fff74afffff75cff03467b737b7bff2bf6d00023bb6004e0bb680133bb60fff73bfffff74dff0346"
    "ff2b03d0bb68434a9342f1d93b7b002b03d0fff71fff00233b737b7b0b2b02d07b7b0c2b08d1fff77ffffff7d1fefb7b"
    "1846fff7a3fe62e07b7b092b10d8fb7b052bc6d8fb7b10333b447a7b03f8102cfb7b0133fb73fb7b1846fff78ffeb8e7"
    "7b7b0d2b0ad1fb7b002bb2d0fb7b013bfb73fb7b1846fff781feaae77b7b0a2ba7d1fb7b002ba4d0fa7bbb799a4201d1"
    "012300e00023fb71fb79002b17d00023bb7310e0bb7b10333b4413f8102cbb7b05331549cb5cdbb29a4201d00023fb71"
    "bb7b0133bb73ba7bbb799a42ead3fb79002b0bd04ff4204301930f4b00930f4ca023802200210020a0470ae00023fb73"
    "0020fff743fefff79bfe01233b7368e700bf1437bd4690bde0ab040808280140f9940208ff083d00304100081dd30108"
    "524144494f204953204c4f434b00000050415353574f52443a000000454e5445522050415353574f5244000057524f4e"
    "472050415353574f524400000a0b0c0d0102030e040506000708090f1213140000000000000000000000000000000000"
    "000038fcfc3800000000000d0d000000000e1e00001e0e00000000000000000020f8f820f8f82000020f0f020f0f0200"
    "387c444747cc98000306041c1c07030030300080c06030000c060301000c0c0080d87ce4bcd84000070f0808070f0800"
    "00101e0e0000000000000000000000000000f0f80c040000000003070c0800000000040cf8f000000000080c07030000"
    "80a0e0c0c0e0a0800002030101030200008080e0e0808000000000030300000000000000000000000000101e0e000000"
    "8080808080808000000000000000000000000000000000000000000c0c00000000000080c06030000c06030100000000"
    "f8fc04c424fcf800070f0908080f0700001018fcfc0000000008080f0f080800080c84c4643c18000e0f0908080c0c00"
    "080c444444fcb800040c0808080f0700c0e0b098fcfc8000000000080f0f08007c7c4444c4c48400040c0808080f0700"
    "f0f84c4444c08000070f0808080f07000c0c0484c47c3c0000000f0f00000000b8fc444444fcb800070f0808080f0700"
    "387c444444fcf800000808080c0703000000003030000000000000060600000000000030300000000000080e06000000"
    "0080c0603018080000000103060c0800404040404040400002020202020202000008183060c0800000080c0603010000"
    "181c04c4e43c18000000000d0d000000000c12120c0000000000000000000000e0f0988c98f0e0000f0f0000000f0f00"
    "04fcfc4444fcb800080f0f08080f0700f0f80c04040c180003070c08080c060004fcfc040cf8f000080f0f080c070300"
    "04fcfc44e40c1c00080f0f08080c0e0004fcfc44e40c1c00080f0f0800000000f0f80c84848c980003070c0808070f00"
    "fcfc404040fcfc000f0f0000000f0f00000004fcfc0400000000080f0f08000000000004fcfc0400070f08080f070000"
    "04fcfcc0f03c0c00080f0f00010f0e0004fcfc0400000000080f0f08080c0e00fcfc387038fcfc000f0f0000000f0f00"
    "fcfc3870e0fcfc000f0f0000000f0f00f0f80c040cf8f00003070c080c07030004fcfc44447c3800080f0f0800000000"
    "f8fc040404fcf800070f080e3c3f270004fcfc44c4fc3800080f0f00000f0f00183c6444c49c1800060e0808080f0700"
    "001c0cfcfc0c1c000000080f0f080000fcfc000000fcfc00070f0808080f0700fcfc000000fcfc000103060c06030100"
    "fcfc008000fcfc00030f0e030e0f03000c3cf0c0f03c0c000c0f0300030f0c00003c7cc0c07c3c000000080f0f080000"
    "1c0c84c4643c1c000e0f0908080c0e000000fcfc0404000000000f0f080800003870e0c0800000000000000103070e00"
    "00000404fcfc0000000008080f0f0000080c0603060c0800000000000000000000000000000000002020202020202020"
    "0000030704000000000000000000000000a0a0a0e0c00000070f0808070f080004fcfc2060c08000080f0708080f0700"
    "c0e0202020604000070f0808080c040080c06024fcfc0000070f0808070f0800c0e0a0a0a0e0c000070f0808080c0400"
    "40f8fc440c180000080f0f0800000000c0e02020c0e02000276f48487f3f000004fcfc4020e0c000080f0f00000f0f00"
    "000020ecec0000000000080f0f0800000000000020ecec0000307040407f3f0004fcfc80c0602000080f0f01030e0c00"
    "000004fcfc0000000000080f0f080000e0e060c060e0c0000f0f000f000f0f0020e0c02020e0c000000f0f00000f0f00"
    "c0e0202020e0c000070f0808080f070020e0c02020e0c000407f7f48080f0700c0e02020c0e02000070f08487f7f4000"
    "20e0c0602060c000080f0f080000000040e0a02020604000040c09090b0e04002020f8fc202000000000070f080c0400"
    "e0e00000e0e00000070f0808070f080000e0e00000e0e0000003070c0c070300e0e0000000e0e000070f0c070c0f0700"
    "2060c080c0602000080c0703070c0800e0e0000000e0e000474f4848683f1f00606020a0e06020000c0e0b09080c0c00"
    "004040f8bc040400000000070f080800000000bcbc0000000000000f0f000000000404bcf84040000008080f07000000"
    "080c040c080c0400000000000000000050574e31000000000000000000000000"
)

PAYLOAD = bytes.fromhex(PAYLOAD_HEX)
if hashlib.md5(PAYLOAD).hexdigest() != PAYLOAD_MD5:
    raise SystemExit("Error: embedded payload is corrupted.")


def encode_bw(addr, target):
    """Thumb-2 B.W (T4)."""
    off = target - (addr + 4)
    if not (-0x1000000 <= off < 0x1000000):
        raise ValueError("branch out of B.W range")
    s = (off >> 24) & 1
    i1 = (off >> 23) & 1
    i2 = (off >> 22) & 1
    imm10 = (off >> 12) & 0x3FF
    imm11 = (off >> 1) & 0x7FF
    j1 = (~(i1 ^ s)) & 1
    j2 = (~(i2 ^ s)) & 1
    hw1 = 0xF000 | (s << 10) | imm10
    hw2 = 0x9000 | (j1 << 13) | (j2 << 11) | imm11
    return hw1.to_bytes(2, "little") + hw2.to_bytes(2, "little")


def build_payload(pin):
    blob = bytearray(PAYLOAD)
    pos = blob.find(PIN_MAGIC)
    if pos < 0:
        raise RuntimeError("no PIN slot in payload")
    blob[pos + 4] = len(pin)
    for i, ch in enumerate(pin):
        blob[pos + 5 + i] = ord(ch) - 0x30
    for i in range(len(pin), 6):
        blob[pos + 5 + i] = 0
    chk = 0
    for b in blob[pos + 4:pos + 11]:
        chk ^= b
    blob[pos + 11] = chk
    return blob, pos


def ask_pin(value):
    if value is not None:
        pin = value.strip()
        if not re.fullmatch(r"[0-9]{4,6}", pin):
            raise SystemExit("Error: PIN must be 4-6 digits.")
        return pin
    while True:
        try:
            pin = input("Radio password (4-6 digits): ").strip()
        except (EOFError, KeyboardInterrupt):
            raise SystemExit("\nCancelled.")
        if re.fullmatch(r"[0-9]{4,6}", pin):
            return pin
        print("  Exactly 4, 5 or 6 digits are required.")


def md5(data):
    return hashlib.md5(data).hexdigest()


def check(image):
    hook = image[HOOK_ADDR - APP_BASE:HOOK_ADDR - APP_BASE + 4]
    if hook == HOOK_NEW:
        print("Image: PATCHED (PIN lock active).")
        return True
    if hook == HOOK_ORIG:
        print("Image: original, no PIN lock.")
        return False
    print("Image: unknown version (hook bytes: %s)." % hook.hex())
    return None


def main():
    ap = argparse.ArgumentParser(
        description="PIN lock patch for the HG-UV98 firmware (V1.1).",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Revert: flash the original dump via IAP 'Download Image'.")
    ap.add_argument("image", help="firmware image .bin (507904 bytes)")
    ap.add_argument("--pin", help="4-6 digit PIN (otherwise prompted)")
    ap.add_argument("-o", "--out", help="output file")
    ap.add_argument("--check", action="store_true", help="only check the image")
    ap.add_argument("--force", action="store_true", help="skip version checks")
    args = ap.parse_args()

    src = Path(args.image)
    if not src.is_file():
        raise SystemExit("File not found: %s" % src)
    data = bytearray(src.read_bytes())

    if len(data) != IMAGE_SIZE:
        raise SystemExit("Error: size is %d bytes, expected %d (0x%X)."
                         % (len(data), IMAGE_SIZE, IMAGE_SIZE))

    if args.check:
        check(data)
        return 0

    hooked = check(data)
    if hooked is None and not args.force:
        raise SystemExit("Wrong image. Only V1.1 (dump) is supported.")
    if hooked is None:
        print("  --force: patching an unknown image.")

    pin = ask_pin(args.pin)
    payload, pin_pos = build_payload(pin)

    if not hooked:
        region = data[PAYLOAD_OFF:PAYLOAD_OFF + len(payload)]
        if any(b != 0xFF for b in region):
            raise SystemExit("Error: payload region 0x%X is not blank." % PAYLOAD_OFF)

    data[PAYLOAD_OFF:PAYLOAD_OFF + len(payload)] = payload
    hook = encode_bw(HOOK_ADDR, PAYLOAD_ADDR)
    if hook != HOOK_NEW:
        raise SystemExit("Internal error: branch encoding changed.")
    data[HOOK_ADDR - APP_BASE:HOOK_ADDR - APP_BASE + 4] = hook

    out = Path(args.out) if args.out else src.with_name(src.stem + "_locked.bin")
    out.write_bytes(data)

    print()
    print("Done.")
    print("  image:      %s" % out)
    print("  size:       %d bytes" % len(data))
    print("  PIN:        %d digits (stored in the image, plaintext)" % len(pin))
    print("  payload:    0x%08X, %d bytes" % (PAYLOAD_ADDR, len(payload)))
    print("  hook:       0x%08X -> %s" % (HOOK_ADDR, hook.hex()))
    print("  input md5:  %s" % md5(bytes(src.read_bytes())))
    print("  output md5: %s" % md5(bytes(data)))
    print()
    print("Flash via IAP 'Download Image', COM 115200 8N1, file %s" % out.name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
