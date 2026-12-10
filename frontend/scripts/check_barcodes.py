"""Draw every sample barcode and read it back with zbar, an independent decoder.

    node scripts/barcode-samples.mjs | python3 scripts/check_barcodes.py
Needs libzbar0 (apt). No Python packages.
"""
import ctypes
import ctypes.util
import json
import sys

zbar = ctypes.CDLL(ctypes.util.find_library("zbar") or "libzbar.so.0")
P = ctypes.c_void_p
for name, res, args in [
    ("zbar_image_scanner_create", P, []), ("zbar_image_scanner_set_config", ctypes.c_int, [P, ctypes.c_int, ctypes.c_int, ctypes.c_int]),
    ("zbar_image_create", P, []), ("zbar_image_destroy", None, [P]), ("zbar_image_set_format", None, [P, ctypes.c_ulong]),
    ("zbar_image_set_size", None, [P, ctypes.c_uint, ctypes.c_uint]), ("zbar_image_set_data", None, [P, P, ctypes.c_ulong, P]),
    ("zbar_scan_image", ctypes.c_int, [P, P]), ("zbar_image_first_symbol", P, [P]), ("zbar_symbol_next", P, [P]),
    ("zbar_symbol_get_data", ctypes.c_char_p, [P]), ("zbar_symbol_get_type", ctypes.c_int, [P])]:
    getattr(zbar, name).restype, getattr(zbar, name).argtypes = res, args

CODE128, SCALE, HEIGHT, QUIET = 128, 3, 40, 10
scanner = zbar.zbar_image_scanner_create()
zbar.zbar_image_scanner_set_config(scanner, 0, 0, 1)


def scan(widths):
    row, dark = bytearray([255] * QUIET * SCALE), True
    for w in widths:
        row += bytes([0 if dark else 255]) * (w * SCALE)
        dark = not dark
    row += bytes([255] * QUIET * SCALE)
    pixels = ctypes.create_string_buffer(bytes(row) * HEIGHT)
    image = zbar.zbar_image_create()
    zbar.zbar_image_set_format(image, int.from_bytes(b"Y800", "little"))
    zbar.zbar_image_set_size(image, len(row), HEIGHT)
    zbar.zbar_image_set_data(image, ctypes.cast(pixels, P), len(row) * HEIGHT, None)
    zbar.zbar_scan_image(scanner, image)
    found, symbol = [], zbar.zbar_image_first_symbol(image)
    while symbol:
        found.append((zbar.zbar_symbol_get_type(symbol), zbar.zbar_symbol_get_data(symbol).decode()))
        symbol = zbar.zbar_symbol_next(symbol)
    zbar.zbar_image_destroy(image)
    return found


failures = 0
for sample in json.load(sys.stdin):
    found = scan(sample["widths"])
    ok = found == [(CODE128, sample["text"])]
    failures += not ok
    print("ok  " if ok else "FAIL", repr(sample["text"]), "" if ok else found)
sys.exit(1 if failures else 0)
