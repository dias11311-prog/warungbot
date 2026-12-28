"""Buat contoh angka harga order ojek (Nunito Black 33 piksel, lisensi OFL) di bawaan.npz.

    python dev/harga_ojek.py Nunito-Black.ttf
"""
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

UKURAN, S = 33, 8


def main(huruf, berkas="bawaan.npz"):
    f = ImageFont.truetype(huruf, UKURAN * S)
    d = dict(np.load(berkas))
    for c in "0123456789p":
        lebar = f.getlength(c)
        im = Image.new("L", (round(lebar), 34 * S))
        ImageDraw.Draw(im).text((0, 26 * S), c, fill=255, font=f, anchor="ls")
        # Titik nolnya garis dasar tulisan di baris ke-26; lebar kotaknya jarak antar huruf.
        d[f"harga||{c}"] = np.asarray(im.resize((round(lebar / S), 34), Image.BOX), np.uint8)
        print(c, round(lebar / S, 2), end="  ")
    print("titik", round(f.getlength(".") / S, 2))
    np.savez_compressed(berkas, **d)


if __name__ == "__main__":
    main(*sys.argv[1:])
