"""Tambah template ojek dan buku hutang dari rekaman.

    python dev/potong_ojek.py jalan.png aplikasi.png buku.png chat.png warung.png depan_hp.png
"""
import sys

import numpy as np

from judul_baru import abu, tambah


def main(berkas, jalan, aplikasi, buku, chat, warung, depan):
    d = dict(np.load(berkas))
    for nama, p, x0, y0, x1, y1 in (("ojek rem", jalan, 2100, 942, 2172, 978), ("ojekkampung", aplikasi, *APP),
                                    ("buku hutang", buku, 1066, 116, 1334, 160), ("buku hutang ikon", warung, 2132, 994, 2248, 1020),
                                    ("ikon ojek", depan, 1229, 871, 1289, 939)):
        tambah(d, nama, x0, y0, abu(p, x0, y0, x1, y1))
    for nama, kotak in (("Tagih halus", (984, 890, 1132, 926)), ("Tagih tegas", (1266, 890, 1414, 926))):
        for k in [k for k in d if k.startswith("teks|") and k.endswith("|" + nama)]:
            del d[k]
        n = max(int(k.split("|")[1]) for k in d) + 1
        d[f"teks|{n}|{nama}"] = np.asarray(abu(chat, *kotak), np.uint8)
    np.savez_compressed(berkas, **d)


APP = (926, 128, 1196, 166)                 # judul "OJEKKAMPUNG" di dalam HP

if __name__ == "__main__":
    main("bawaan.npz", *sys.argv[1:])
