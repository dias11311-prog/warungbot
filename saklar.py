"""Saklar dan angka yang bisa diubah dari panel. Yang diubah disimpan di ~/.warungbot/config.json."""
import json
import os
import re
import threading

# (judul, [(kunci, nama, keterangan)])
FITUR = [
    ("Warung", [
        ("melayani", "Melayani pembeli", "Ketuk barang sesuai kertas pesanan"),
        ("buka_warung", "Buka warung sendiri", "Batas jamnya di tab Angka"),
        ("borongan", "Terima borongan", "Pesanan borongan langsung diterima"),
        ("harga", "Samakan harga jual", "Label hijau atau oranye disamakan dengan harga pasaran"),
        ("bayar_sewa", "Bayar sewa kios", "Tagihan sewa langsung dibayar"),
        ("promosi", "Promosi warung", "Tonton iklannya kalau promosi mati"),
        ("restock", "Restock lewat HP", "Batas stoknya di tab Angka"),
        ("utang", "Kasih utang", "Mati: kamu yang pilih di popupnya"),
        ("utang_dana", "Utang lewat DANA", "Cicil 0% dulu, baru buku utang"),
        ("tagih_penuh", "Tagih utang penuh", "Mati: kamu yang pilih di popupnya"),
        ("lawan_preman", "Lawan preman", "Terima tantangan dan mainkan"),
        ("minigame", "Terima ajakan main", "Tekan Main! kalau pembeli mengajak"),
    ]),
    ("Luar warung", [
        ("sapa_warga", "Sapa warga", "Satu kali per orang per hari"),
        ("mancing", "Mancing", "Tombol Lanjut tetap kamu"),
        ("sampingan", "Kerja sampingan", "Mati: daftarnya di tab Main ikut mati"),
        ("upah_otomatis", "Terima upah biasa sendiri", "Mati: kamu bisa pilih 2x lewat iklan"),
        ("iklan_tutup", "Tutup iklan", "Tekan X setelah iklan selesai"),
    ]),
]
KERJA = [("nasi kotak", "Nasi kotak"), ("sembako", "Bagi sembako"), ("rengginang", "Bikin rengginang"),
         ("packing", "Packing pesanan"), ("antar", "Antar pesanan"), ("angkut", "Angkut material"),
         ("panen padi", "Panen padi"), ("laundry", "Laundry"), ("masjid", "Gosok sajadah"), ("wipol", "Pel masjid"),
         ("sunlight", "Cuci piring"), ("telusuri", "Telusuri noda"), ("kebun", "Kebun buah")]
WARUNG = [("kembalian", "Hitung kembalian"), ("bungkus", "Bungkus rapi"), ("tebak", "Tebak pesanan"),
          ("qris", "Cek QRIS")]
# Saklar biasa yang tampil bareng minigame warung. Bawaannya mati.
PERINGKAT = ("adu_peringkat", "Adu Laris (peringkat)", "Akunmu bisa berisiko")
# (kunci, nama, satuan, paling kecil, paling besar)
ANGKA = [
    ("restock_batas", "Belanja kalau stok tinggal", "barang", 1, 900),
    ("restock_jumlah", "Stok yang dituju", "barang", 5, 999),
    ("restock_diskon_kecil", "Saat promo 10%", "barang", 5, 999),
    ("restock_diskon_besar", "Saat promo 15% ke atas", "barang", 5, 999),
    ("restock_maks_persen_uang", "Uang yang boleh dipakai", "%", 10, 100),
    ("energi_min", "Ngopi atau makan di energi", "%, 0 = mati", 0, 90),
    ("energi_min_kerja", "Tolak kerja di bawah energi", "%", 0, 90),
    ("mancing_energi_min", "Berhenti mancing di energi", "%", 0, 90),
    ("adu_jeda", "Jeda klik Adu Laris", "detik", 0.05, 5),
    ("jam_tutup", "Terakhir buka warung", "jam game", None, None),
]
BOLEH = {k for _, isi in FITUR for k, _, _ in isi} | {PERINGKAT[0]}
GAME = dict(KERJA + WARUNG)
_kunci = threading.Lock()


def keadaan(cfg):
    """Untuk panel: isi semua saklar dan angka sekarang."""
    mati = cfg.get("game_mati", [])
    return {**{k: bool(cfg[k]) for k in BOLEH}, **{"game:" + g: g not in mati for g in GAME},
            **{k: cfg[k] for k, *_ in ANGKA}}


def daftar():
    game = lambda isi: [("game:" + k, n, "") for k, n in isi]
    return {"fitur": FITUR + [("Kerja sampingan", game(KERJA)), ("Minigame warung", game(WARUNG) + [PERINGKAT])], "angka": ANGKA}


def bawaan(cfg, folder, awal):
    """Semua angka kembali ke bawaan. Saklar tidak disentuh."""
    with _kunci:
        berkas = os.path.join(folder, "config.json")
        pribadi = {}
        if os.path.exists(berkas):
            with open(berkas) as f:
                pribadi = json.load(f)
        for k, *_ in ANGKA:
            pribadi.pop(k, None)
            cfg[k] = awal[k]
        with open(berkas + ".baru", "w") as f:
            json.dump(pribadi, f, indent=1)
        os.replace(berkas + ".baru", berkas)
    return "semua angka kembali ke bawaan"


def atur(cfg, folder, kunci, nilai):
    """Ubah satu setelan: langsung berlaku dan tersimpan. ValueError kalau tidak masuk akal. Hasil: kalimat catatan."""
    with _kunci:
        if kunci in BOLEH or kunci[:5] == "game:" and kunci[5:] in GAME:
            if not isinstance(nilai, bool):
                raise ValueError(kunci)
            nama = next((n for _, isi in FITUR + [("", [PERINGKAT])] for k, n, _ in isi if k == kunci), None) or GAME[kunci[5:]]
            teks = f"{nama}: {'NYALA' if nilai else 'MATI'}"
            if kunci[:5] == "game:":
                mati = [g for g in cfg.get("game_mati", []) if g != kunci[5:]]
                kunci, nilai = "game_mati", mati if nilai else mati + [kunci[5:]]
        else:
            nama, satuan, kecil, besar = next((a[1:] for a in ANGKA if a[0] == kunci), (None,) * 4)
            if nama is None:
                raise ValueError(kunci)
            if kecil is None:
                c = re.fullmatch(r"([01]?\d|2[0-3])[.:]([0-5]\d)", str(nilai))
                if not c:
                    raise ValueError(kunci)
                nilai = f"{int(c[1]):02d}.{c[2]}"
            elif isinstance(nilai, bool) or not isinstance(nilai, (int, float) if isinstance(kecil, float) else int) or not kecil <= nilai <= besar:
                raise ValueError(kunci)
            teks = f"{nama}: {nilai}"
        berkas = os.path.join(folder, "config.json")
        pribadi = {}
        if os.path.exists(berkas):
            with open(berkas) as f:
                pribadi = json.load(f)
        pribadi[kunci] = nilai
        with open(berkas + ".baru", "w") as f:
            json.dump(pribadi, f, indent=1)
        os.replace(berkas + ".baru", berkas)
        cfg[kunci] = nilai
    return teks
