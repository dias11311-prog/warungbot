"""Restock lewat HP dalam game: STOK > Belanja lewat HP > Checkout > Bayar.

Hanya memakai saldo di dalam game (neobank). Koordinat dalam skala 2000x900.
"""
import re

import numpy as np

from baca import potongan
from layar import abu, cari_teks
from minigame import kuning, potong

KARTU_X = (351, 675, 1000, 1323)
ONGKIR = 10000
TIAP = 5                         # tombol +5
KURANG, TAMBAH, TAMBAH5 = 36, 216, 277   # jarak tombol dari tepi kiri kartu


def rencana(kartu, anggaran, cfg):
    """Isi "beli" tiap kartu: kekurangannya saja supaya TOTAL stok jadi `restock_jumlah` (diskon lebih banyak)."""
    pilih = []
    for k in kartu:
        k["beli"] = 0
        n = cfg["restock_jumlah"]
        if k["diskon"]:
            # Promo cuma boleh menambah: target biasa yang sudah dinaikkan pemain jangan malah turun.
            n = max(n, cfg["restock_diskon_besar"] if k["diskon"] >= 15 else cfg["restock_diskon_kecil"])
        k["target"] = min(n, k["maks"])
        if k["stok"] + k["qty"] < k["target"]:
            pilih.append(k)
    pilih.sort(key=lambda k: k["stok"])
    # Uang pas-pasan: yang paling tipis naik dulu, baru sisanya, terakhir jatah diskon.
    for batas in (cfg["restock_minimal"], cfg["restock_jumlah"], 10 ** 6):
        for k in pilih:
            kurang = min(batas, k["target"]) - k["stok"] - k["qty"] - k["beli"]
            n = max(0, min(kurang, anggaran // k["harga"]))
            k["beli"] += n
            anggaran -= k["harga"] * n
    return anggaran


class Belanja:
    def __init__(self, mesin):
        self.m = mesin
        self.lagi = 0.0                 # tidak belanja sebelum waktu ini
        self.diketuk = 0                # barang yang sudah coba ditambahkan di belanja ini
        self.ragu = False               # ada jumlah di keranjang yang tidak terbaca
        self.kurang = True              # masih ada barang di bawah target sesudah keranjang diisi
        self.gagal = 0                  # belanja gagal beruntun
        self.terbuka = self.miskin = False      # HP-nya sempat terbuka; uangnya tidak cukup
        self.sudah = {}                 # titik rak -> kapan dipesan (menunggu kurir)
        self.tipis = []
        self.tunda_buka = 0.0           # jangan tekan "Buka Warung" sebelum waktu ini

    # ---------- baca ----------
    def menipis(self, a):
        """Titik rak yang stoknya tinggal `restock_batas` atau kurang. Angkanya tak terbaca: yang merah."""
        hasil, batas = [], min(self.m.cfg["restock_batas"], self.m.cfg["restock_jumlah"] - 1)
        for s in self.m.pembaca.rak(a):
            if s["panel"] == "pulsa":
                continue                    # pulsa tidak punya stok, tapi kartunya ada yang merah
            r = a[s["y"] - 18:s["y"] + 23, s["x"] + 42:s["x"] + 83].astype(np.int16)
            merah = (r[..., 0] > 170) & (r[..., 1] < 75) & (r[..., 2] < 75)
            pinggir = r.min(2) > 200
            n = self.sisa(a, s["x"], s["y"])
            if n <= batas if n is not None else merah.mean() > 0.35 and pinggir.mean() > 0.08:
                hasil.append((s["x"], s["y"]))
        return hasil

    def sisa(self, a, x, y):
        """Angka di lingkaran stok sebuah barang; 0 kalau tertulis HABIS; None kalau tidak yakin."""
        r = a[y - 20:y + 25, x + 10:x + 83].astype(np.int16)
        # HABIS: lonjong abu-abu yang lebih lebar dari lingkaran biasa.
        abu2 = (r.max(2) - r.min(2) < 22) & (r.max(2) > 80) & (r.max(2) < 140)
        if abu2[4:41, 6:66].mean() > 0.45 and (r[8:37, 8:64].min(2) > 200).mean() > 0.08:
            return 0
        r = a[y - 16:y + 21, x + 44:x + 81].astype(np.int16)
        t, l = np.mgrid[-18:19, -18:19]
        dalam = t * t + l * l < 17 * 17             # tanpa garis tepi putihnya
        gelap = (r.max(2) < 70) | (r[..., 0] > 170) & (r[..., 1] < 75) & (r[..., 2] < 75)
        if gelap[dalam].mean() < 0.35:
            return None
        s = self.m.bawaan.angka((r.min(2) > 160) & dalam)
        return int(s) if s.isdigit() and len(s) < 4 else None

    def saldo(self, a):
        """Saldo neobank. Kalau DANA sudah aktif, saldo DANA tertulis di sebelah kanannya."""
        m = potong(a, 1130, 114, 1650, 140).min(2) > 150
        b = [p for p in potongan(m) if p[2].sum() >= 8]
        if not b:
            return None
        alas = np.median([y + k.shape[0] for _, y, k in b])
        for x, y, k in b:                               # huruf p dari "Rp" yang paling kiri
            if y + k.shape[0] < alas + 3 or k.shape[0] < 10:
                continue
            awal = akhir = x + k.shape[1]
            for x2, _, k2 in b:
                if x2 >= awal:
                    if x2 - akhir > 11:
                        break
                    akhir = x2 + k2.shape[1]
            s = self.m.bawaan.angka(m[:, awal:akhir], "nunito")
            return int(s) if s.isdigit() else None
        return None

    def _baca_kecil(self, r, pola):
        """Baris tulisan kecil -> hasil re yang hurufnya paling mirip, atau None.

        Terang tulisannya beda-beda, jadi beberapa ambang dicoba; yang menang bukan yang pertama cocok.
        """
        P, terbaik = self.m.bawaan.pembaca, (0.0, None)
        daftar = self.m.bawaan.kecil + P.angka
        dasar, puncak = float(np.median(r)), float(np.percentile(r, 99.5))
        if puncak - dasar < 50:
            return None
        for bagian in (0.35, 0.42, 0.5, 0.58, 0.66):
            huruf = [p for p in potongan(r > dasar + bagian * (puncak - dasar)) if p[2].sum() >= 8]
            if not huruf:
                continue
            tinggi = max(k.shape[0] for _, _, k in huruf)
            s, nilai = "", []
            for _, _, k in huruf:
                if k.shape[0] >= tinggi * 0.45:
                    c, n, _ = P._paling_mirip(k, daftar, 0.45)
                    s += c if c and n >= 0.5 else "?"
                    nilai.append(n)
            c = re.search(pola, s)
            if c:
                n = float(np.mean(nilai[c.start():c.end()]))
                if n > terbaik[0]:
                    terbaik = (n, c)
        return terbaik[1]

    def _stok(self, r):
        """(cocokan stok/maks, jumlah yang sedang dikirim) dari tulisan "Stok 11/100 (+5 dikirim)"."""
        s = self._baca_kecil(r, r"(\d{1,3})/(\d00|\d{2})(?=\D|$)")
        if not s:
            return None, 0
        sisa = s.string[s.end():]
        if len(sisa) < 4:
            return s, 0
        n = re.match(r"\?{1,3}(\d{1,2})\?", sisa)
        return s, int(n[1]) if n else TIAP

    def _promo(self, garis):
        """Potongan dari baris merah "PROMO -20%": 0 (tidak ada), 10, 15, atau 20 (dua puluh ke atas)."""
        merah = (garis[..., 0] > 130) & (garis[..., 1] < 90) & (garis[..., 0] - garis[..., 1] > 70)
        if merah.sum() < 250:
            return 0
        # Letak kedua angkanya tetap, sedangkan "%"-nya sering menempel: potong langsung di tempatnya.
        b, r = self.m.bawaan, garis[..., 0]
        dasar, puncak = float(np.median(r)), float(np.percentile(r, 99.5))

        def nilai(x0, x1, boleh):
            daftar = [t for t in b.kecil + b.pembaca.angka if t[0] in boleh]
            return max(b.pembaca._paling_mirip(r[:, x0:x1] > dasar + n * (puncak - dasar), daftar, 0.6)[1]
                       for n in (0.42, 0.5, 0.58, 0.66))
        if max(nilai(99, 112, "234567"), 0.35) > nilai(99, 112, "1"):
            return 20
        return 15 if nilai(112, 123, "5") > max(nilai(112, 123, "0"), 0.3) else 10

    def kartu(self, a):
        b, hasil = self.m.bawaan, []
        for x in KARTU_X:
            kol = a[:830, round((x + 254) * 1.2)].astype(np.int16)
            ys = np.where((kol[:, 0] > 240) & (np.abs(kol[:, 1] - 208) < 14) & (kol[:, 2] < 100))[0]
            ys = ys[ys > 255]
            if not len(ys):
                continue
            for q in np.split(ys, np.where(np.diff(ys) > 3)[0] + 1):
                y0, y1 = q[0] / 1.2, q[-1] / 1.2
                if y1 - y0 < 44 or y0 < 280:
                    continue
                s, dikirim = self._stok(potong(a, x + 126, y0 - 30, x + 310, y0 - 3).max(2))
                garis = potong(a, x + 92, y0 - 53, x + 310, y0 - 30)
                diskon = self._promo(garis)
                naik = 24 if diskon else 0
                # Di tampilan baru baris promonya selalu disediakan, jadi harganya 30 piksel lebih atas.
                harga = next((h for h in (b.rupiah(potong(a, x + 92, y0 - 53 - n, x + 310, y0 - 30 - n).max(2) > 150,
                                                   "nunito") for n in (naik, 30)) if h), None)
                qty = b.angka(potong(a, x + 95, y0 + 12, x + 155, y1 - 12).max(2) > 110, "nunito")
                if s and harga and qty.isdigit():
                    hasil.append({"x": x, "y": (y0 + y1) / 2, "stok": int(s[1]) + dikirim, "asli": int(s[1]), "maks": int(s[2]),
                                  "harga": harga, "diskon": diskon, "qty": int(qty)})
        return sorted(hasil, key=lambda k: (round(k["y"] / 60), k["x"]))

    # ---------- langkah ----------
    def perlu(self, a):
        if not self.m.cfg["restock"] or self.m.jam.time() < self.lagi:
            return False
        kini = self.m.jam.time()
        self.sudah = {k: t for k, t in self.sudah.items() if kini - t < self.m.cfg["restock_tunggu_kurir"]}
        tipis = self.menipis(a)
        self.sudah = {k: t for k, t in self.sudah.items() if k in tipis}
        self.tipis = tipis
        # Kiriman di jalan belum masuk angka stok: belanja lagi sekarang berarti beli dobel.
        # Barang merah yang belum ikut kiriman itu tetap dibeli; yang sedang dikirim terbaca di daftar belanja.
        return any(t not in self.sudah for t in tipis)

    def _tunggu(self, syarat, detik=5):
        """Frame pertama yang memenuhi syarat(frame), atau None."""
        batas = self.m.jam.time() + detik
        a = None
        while self.m.jalan and self.m.jam.time() < batas:
            self.m.jam.sleep(0.25)
            a = self.m._frame()
            if a is not None and syarat(a):
                return a
            if a is not None and self.m.modul[0].menunggu(a):
                return None
        return None

    def _ketuk(self, x, y):
        self.m.hp.ketuk(x * 1.2, y * 1.2)

    def _gulung(self, a, arah, cepat=False):
        """Geser daftar barang: 1 = ke bawah, -1 = ke atas. Frame barunya, atau None kalau sudah mentok."""
        if cepat:
            self.m.hp.seret(1200, 400, 1200, 800, 250)
        else:
            # Kurang dari tinggi daerah yang terbaca, supaya tidak ada baris yang terlompati.
            y = (740, 440) if arah > 0 else (440, 740)
            self.m.hp.seret(1200, y[0], 1200, y[1], 700)
        self.m.jam.sleep(0.25 if cepat else 0.6)
        r = lambda f: f[330:830:9, 420:1980:9].astype(np.int16)
        b = self.m._frame()
        for _ in range(6):                              # tunggu gulungannya benar-benar berhenti
            c = self.m._frame()
            if b is None or c is None:
                return None
            diam = np.abs(r(b) - r(c)).mean() < 1
            b = c
            if diam:
                break
        return None if np.abs(r(b) - r(a)).mean() < 2 else b

    def _ke_atas(self, a):
        """Game mengingat posisi daftar terakhir, padahal barang yang menipis ada di paling atas."""
        for _ in range(14):
            b = self._gulung(a, -1, True)
            if b is None:
                break
            a = b
        return a

    def _baca_qty(self, kartu, berubah):
        """Isi "qty" dari layar sesudah angkanya diam. True kalau semua kartu terbaca.

        berubah: kartu yang barusan diketuk. Layar sering telat: selama angkanya masih angka lama,
        mengoreksi berarti menambah dobel.
        """
        m, lama = self.m, [k["qty"] for k in kartu]
        batas, akhir, kini = m.jam.time() + 3.0, None, None
        while m.jalan and m.jam.time() < batas:
            m.jam.sleep(0.3)
            a = m._frame()
            layar = self.kartu(a) if a is not None else []
            kini = [next((q["qty"] for q in layar if q["x"] == k["x"] and abs(q["y"] - k["y"]) < 8), None) for k in kartu]
            sampai = all(kini[i] is not None and (k not in berubah or kini[i] != lama[i]) for i, k in enumerate(kartu))
            if kini == akhir and (sampai and all(kini[kartu.index(k)] == k["mau"] for k in berubah) or
                                  m.jam.time() > batas - 1.2):
                break
            akhir = kini
        for k, q in zip(kartu, kini or []):
            if q is not None:
                k["qty"] = q
        return bool(kini) and None not in kini

    def _isi_halaman(self, a, anggaran):
        """Lengkapi barang yang sedang terlihat. (jumlah yang ditambah, sisa anggaran, kartu)"""
        kartu = self.kartu(a)
        if not kartu:
            return 0, anggaran, kartu
        awal = [k["qty"] for k in kartu]
        rencana(kartu, anggaran, self.m.cfg)
        for k in kartu:
            k["mau"] = k["qty"] + k["beli"]
        for _ in range(5):
            # Dua kali diketuk angkanya tetap: jangan diteruskan, bisa jadi cuma angkanya yang salah baca.
            beda = [k for k in kartu if k["qty"] != k["mau"] and k.get("diam", 0) < 2]
            if not beda or not self.m.jalan:
                break
            lama = [k["qty"] for k in beda]
            self.diketuk += sum(k["mau"] - k["qty"] for k in beda)
            for k in beda:
                n = k["mau"] - k["qty"]
                tombol = [TAMBAH5] * (n // TIAP) + [TAMBAH] * (n % TIAP) if n > 0 else [KURANG] * -n
                for dx in tombol:
                    self._ketuk(k["x"] + dx, k["y"])
                    self.m.jam.sleep(0.12)
            jelas = self._baca_qty(kartu, beda)
            for k, q in zip(beda, lama):
                k["diam"] = k.get("diam", 0) + 1 if k["qty"] == q else 0
            self.ragu |= not jelas
        self.kurang |= any(k["stok"] + k["qty"] < k["target"] for k in kartu)
        tambah = [k["qty"] - q for k, q in zip(kartu, awal)]
        return sum(tambah), anggaran - sum(n * k["harga"] for n, k in zip(tambah, kartu)), kartu

    def _isi_keranjang(self, a, anggaran):
        """Isi dari atas ke bawah, lalu periksa lagi sambil naik: yang terlewat atau kurang dilengkapi."""
        total = self.diketuk = 0
        self.kurang = self.ragu = False
        cukup = max(self.m.cfg[k] for k in ("restock_jumlah", "restock_diskon_kecil", "restock_diskon_besar"))
        for arah in (1, -1):
            if arah < 0 and total > 0 and not self.kurang and not self.ragu:
                break                                   # semua sudah pas: pembeli menunggu, jangan diperiksa ulang
            for _ in range(12):
                n, anggaran, kartu = self._isi_halaman(a, anggaran)
                total += n
                # Daftar urut dari stok paling sedikit: berhenti begitu semua di halaman ini sudah banyak.
                if arah > 0 and (not kartu or min(k["asli"] for k in kartu) >= cukup):
                    break
                b = self._gulung(a, arah)
                if b is None:
                    break                               # sudah mentok
                a = b
        return total if total > 0 else max(0, self.diketuk)     # angkanya tak terbaca: halaman bayar yang memastikan

    def _tutup(self):
        """Kembali ke warung dari halaman HP mana pun."""
        m = self.m
        for _ in range(12):
            a = m._frame()
            if a is None:
                return
            if m.pembaca.pesanan(a) is not None or m.bawaan.cari_judul(a, "baru keluar warung", 10, 30):
                return
            if m.modul[0].menunggu(a):
                return
            t = m.bawaan.tombol(a, ["Lanjut"])
            if m.bawaan.ada_judul(a, "bayar?"):
                self._ketuk(767, 642)                   # Batal, letaknya sama di tampilan lama dan baru
            elif "Lanjut" in t:
                m.hp.ketuk(*t["Lanjut"])
            elif m.bawaan.ada_judul(a, "hp"):
                self._ketuk(1418, 811)                  # TUTUP HP
            m.jam.sleep(0.8)

    def kerja(self, dialog=None):
        """dialog: titik tombol "Belanja di HP" kalau dipanggil dari popup stok belum cukup."""
        m = self.m
        m.status = "restock"
        berhasil, mulai, self.terbuka, self.miskin = False, m.jam.time(), False, False
        try:
            berhasil = self._belanja(dialog)
        finally:
            kini = m.jam.time()
            # Gagal biasanya karena popup atau layar telat: segera dicoba lagi. Stok habis lebih mahal daripada mencoba.
            self.gagal = 0 if berhasil else self.gagal + 1
            self.lagi = kini + (30 if berhasil else 180 if self.miskin else min(90, 8 * 2 ** min(self.gagal, 5)))
            if berhasil:
                self.sudah.update({t: kini for t in self.tipis})
            self._tutup()
            if m.jam.time() - mulai > 5:
                m.catat(f"belanja di HP makan {m.jam.time() - mulai:.0f} dtk")

    def _cari_stok(self, a):
        """Titik ikon STOK di baris bawah. Letaknya berubah menurut versi game dan buka/tutupnya warung."""
        terbaik = (0.0, (0, 0))
        # Pertama hanya huruf putihnya yang dibandingkan: di belakangnya pemandangan warung, bisa apa saja.
        for n in ("stok putih", "stok putih 2", "baru stok", "stok"):
            putih, t = n.startswith("stok putih"), self.m.bawaan.judul_[n][2]
            if putih:
                t = np.clip(t, 185, 240)
            for y in range(940, 1068 - t.shape[0], 14):     # tinggi barisnya pernah berubah antar versi
                r = a[y:y + t.shape[0] + 14, 1150:2350]
                r = np.clip(r.min(2).astype(np.float32), 185, 240) if putih else abu(r)
                if r.max() < 200:
                    continue
                for x0 in range(0, r.shape[1] - t.shape[1], 60):
                    q = r[:, x0:x0 + t.shape[1] + 64]
                    nilai = cari_teks(q, t)
                    if putih and nilai > 0.4:           # pencarian melompat 2 piksel: coba juga posisi ganjil
                        nilai = max(nilai, *(cari_teks(q[i:, j:], t) for i, j in ((0, 1), (1, 0), (1, 1))))
                    terbaik = max(terbaik, (nilai, (1150 + x0 + 32 + t.shape[1] // 2, y + 7 - 60)))
            if terbaik[0] > 0.8:
                break
        return terbaik[1] if terbaik[0] > 0.75 else None

    def _buka_hp(self, dialog):
        """Sampai ke halaman Belanja Online. True kalau berhasil."""
        m, b = self.m, self.m.bawaan
        if dialog:
            m.catat("stok belum cukup buat buka warung, belanja dulu", True)
            m.hp.ketuk(*dialog)
            return self._tunggu(lambda a: b.ada_judul(a, "belanja")) is not None
        a = m._frame()
        p = m.pembaca.pesanan(a) if a is not None else None
        if p is None or p and not m.saat_ramai:
            return False
        p = self._cari_stok(a)
        if p is None:
            m.catat("tombol STOK tidak ketemu, restock dilewati", True)
            return False
        m.catat("stok menipis, buka belanja")
        m.hp.ketuk(*p)
        siap = lambda a: b.ada_judul(a, "belanja") or b.tombol(a, ["Belanja lewat HP"]) or b.belanja_hijau(a)
        a = self._tunggu(siap, 4)
        if a is None:
            return False
        if b.ada_judul(a, "belanja"):
            return True
        t = b.tombol(a, ["Belanja lewat HP"])
        m.hp.ketuk(*(t["Belanja lewat HP"] if t else b.belanja_hijau(a)))
        return self._tunggu(lambda a: b.ada_judul(a, "belanja")) is not None

    def _di(self, *judul):
        """Syarat _tunggu: salah satu judul ini terlihat, di letak lama atau baru."""
        b = self.m.bawaan
        return lambda a: any(b.ada_judul(a, n) for j in judul for n in (j, "baru " + j) if n in b.judul_)

    def _lanjut(self, judul):
        """Tombol kuning lebar di halaman checkout/kurir, di mana pun letaknya, lalu tunggu `judul`."""
        m, b = self.m, self.m.bawaan
        m.jam.sleep(0.3)
        a = m._frame()
        k = [q for q in (b.kotak_kuning(a) if a is not None else []) if q[2] - q[0] > 260 and q[1] > 500]
        if not k:
            m.catat("tombol lanjut di halaman bayar tidak ketemu, restock dibatalkan", True)
            return None
        x0, y0, x1, y1 = max(k, key=lambda q: q[1])
        m.hp.ketuk((x0 + x1) // 2, (y0 + y1) // 2)
        return self._tunggu(self._di(judul))

    def _belanja(self, dialog=None):
        m, b = self.m, self.m.bawaan
        self.terbuka = self._buka_hp(dialog)
        if not self.terbuka:
            return False
        m.jam.sleep(0.4)
        a = m._frame()
        saldo = self.saldo(a)
        if not saldo:
            m.catat("saldo tidak terbaca, restock dibatalkan", True)
            return False
        batas = min(saldo * m.cfg["restock_maks_persen_uang"] // 100, saldo - ONGKIR)
        jumlah = self._isi_keranjang(self._ke_atas(a), batas)
        a = m._frame()
        if a is not None:
            self._ke_atas(a)                            # belanja berikutnya mulai dari atas lagi
        if not jumlah and not self.kurang:
            m.catat("belum perlu belanja: yang menipis sudah dikirim")
            return True
        if not jumlah:
            self.miskin = True
            m.catat("restock batal: uang belum cukup atau tidak ada yang perlu dibeli", True)
            return False
        self._ketuk(1585, 735)                          # Checkout
        if self._tunggu(self._di("checkout")) is None:
            return False
        if self._lanjut("kurir") is None or self._lanjut("bayar?") is None:     # kurir bawaan game
            return False
        m.jam.sleep(0.4)
        a = m._frame()
        # Dicek sebelum memilih neobank: di tampilan baru ketukan itu bisa langsung membayar.
        total = b.rupiah(kuning(potong(a, 880, 300, 1120, 350))) if a is not None else None
        # Ongkir belum masuk hitungan keranjang (kurir Cepat dua kali lipatnya).
        if total is None or total > min(saldo, max(0, batas) + 3 * ONGKIR):
            m.catat(f"restock dibatalkan, total {total} tidak wajar untuk saldo {saldo}", True)
            return False
        self._ketuk(696, 505)                           # neobank
        a = self._tunggu(lambda a: b.ada_judul(a, "belanja") or b.tombol(a, ["Ya, bayar"]))
        if a is None:
            return False
        if not b.ada_judul(a, "belanja"):
            m.hp.ketuk(*b.tombol(a, ["Ya, bayar"])["Ya, bayar"])
        m.catat(f"restock {jumlah} barang, Rp{total}", True)
        m.jam.sleep(1.5)
        return True


class StokKurang:
    """Popup "Stok belum cukup": game menolak buka warung selama ada barang yang stoknya di bawah 2."""
    nama = "stok kurang"

    def __init__(self, mesin):
        self.m = mesin

    def kenal(self, a):
        b = self.m.bawaan
        self.titik = b.cari_judul(a, "belanja di hp", 20, 60) if b.ada_judul(a, "stok kurang") else None
        return self.titik is not None

    def kerja(self, a):
        m = self.m
        kini = m.jam.time()
        if not m.cfg["restock"]:
            m.status = "stok belum cukup, kamu yang belanja"
            m.jam.sleep(0.5)
        elif kini >= m.belanja.lagi:
            m.belanja.kerja(self.titik)
            m.belanja.tunda_buka = m.jam.time() + 20
        else:                               # barusan belanja: tutup popupnya, kurirnya butuh waktu
            m.status = "menunggu kurir"
            m.hp.ketuk(self.titik[0] - 304, self.titik[1])
            m.belanja.tunda_buka = kini + 20
            m.jam.sleep(0.8)


class Harga:
    """Harga jual disamakan dengan harga pasaran/disarankan, lewat aplikasi Harga Jual di HP dalam game.

    Label harga di rak hijau = lebih murah, oranye = lebih mahal dari pasaran. Koordinat layar asli.
    """
    IKON_HP, APLIKASI, TUTUP = (182, 960), (1260, 498), (1370, 997)
    LAMA = 150                              # paling lama membuka HP. Jam game berhenti selama HP terbuka.

    def __init__(self, mesin):
        self.m = mesin
        self.lagi, self.gagal, self.terbuka, self.kabur = 0.0, 0, False, 0

    def salah(self, a):
        """Banyaknya barang di rak yang label harganya hijau atau oranye."""
        n = 0
        for s in self.m.pembaca.rak(a):
            if s["panel"] == "pulsa":
                continue
            r, g, b = np.moveaxis(a[s["y"] + 28:s["y"] + 48, s["x"] - 86:s["x"] - 26].astype(np.int16), 2, 0)
            hijau = (g - r > 50) & (g - b > 35) & (g > 100) & (g < 175)
            oranye = (r - g > 65) & (g - b > 35) & (r > 150) & (r < 235)
            n += bool(max(hijau.mean(), oranye.mean()) > 0.25)
        return n

    def perlu(self, a):
        return self.m.cfg["harga"] and self.m.jam.time() >= self.lagi and self.salah(a) > 0

    def _di_harga(self, a):
        return self.m.bawaan.ada_judul(a, "harga jual")

    def _hp_terbuka(self, a):
        return self.m.bawaan.ada_judul(a, "tutup hp")

    def baris(self, a):
        """Barang yang kotaknya terlihat utuh: [{y, harga, acuan}]. Yang tidak yakin terbaca: None."""
        k = a[200:946, 1410].astype(np.int16)
        ys = np.flatnonzero((k[:, 0] > 235) & (np.abs(k[:, 1] - 208) < 16) & (k[:, 2] < 110)) + 200
        hasil = []
        for q in np.split(ys, np.flatnonzero(np.diff(ys) > 3) + 1) if len(ys) else []:
            y0, y1 = int(q[0]), int(q[-1])
            if y1 - y0 < 80 or y0 < 212 or y1 > 934:
                continue
            c = (y0 + y1) // 2
            harga = self._rp(a[c - 17:c + 20, 1282:1396].min(2))
            acuan = self._acuan(a[y0 - 2:y1 + 3, 998:1226].max(2))
            # Salah baca satu angka saja bikin harga ngawur: yang jauh dari harga sekarang tidak dipercaya.
            if harga is None or acuan is None or not 0.5 < harga / acuan < 2:
                harga = acuan = None
            hasil.append({"y": (y0 + y1) // 2, "harga": harga, "acuan": acuan})
        return hasil

    def _acuan(self, r):
        """Harga di baris "Disarankan Rp3.500" atau "Pasaran Rp3.300": tulisan ber-Rp pertama, sebelum "Untung"."""
        dapat = []
        tepi = np.flatnonzero(np.diff(np.concatenate(([0], (r > 105).any(1), [0]))))
        for y0, y1 in zip(tepi[::2], tepi[1::2]):
            if y1 - y0 < 11:
                continue
            t = r[max(0, y0 - 1):y1 + 1]
            x = np.flatnonzero((t > 90).any(0))
            for kata in np.split(x, np.flatnonzero(np.diff(x) > 5) + 1):
                n = self._rp(t[:, max(0, kata[0] - 1):kata[-1] + 2])
                if n:
                    dapat.append(n)
                    break
        # Dua-duanya harus terbaca (acuan dan untung), supaya untung tidak pernah dikira acuan.
        return dapat[0] if len(dapat) >= 2 and dapat[0] >= 100 else None

    def _rp(self, t):
        """Potongan "Rp3.500" (terang) -> 3500. Kata lain atau meragukan -> None.

        Huruf p sering menempel ke angka pertama, tergantung ambangnya: dicoba beberapa, diambil suara terbanyak.
        """
        t = t.astype(np.float32)
        dasar, puncak = float(np.median(t)), float(np.percentile(t, 99))
        dasar = min(dasar, float(np.percentile(t, 25)))
        suara = {}
        for bagian in (0.4, 0.5, 0.6, 0.7, 0.8):
            k = [p for p in potongan(t > dasar + bagian * (puncak - dasar)) if p[2].sum() >= 8]
            k = [p for p in k if p[2].shape[0] >= 8]
            if not 4 <= len(k) <= 9:
                continue
            alas = [y + p.shape[0] for _, y, p in k]
            h = k[1][2].shape
            # Huruf kedua "p": kakinya turun melewati yang lain, dan tidak lebih lebar dari satu huruf.
            if alas[1] < max(alas[0], *alas[2:]) + 2 or h[1] > h[0] * 0.95:
                continue
            s = ""
            for _, _, p in k[2:]:
                c, skor, _ = self.m.bawaan.pembaca._paling_mirip(p, self.m.bawaan.pembaca.angka, 0.45)
                s += c if c and skor >= 0.6 else "?"
            if s.isdigit() and int(s) % 50 == 0 and s[0] != "0":
                suara[int(s)] = suara.get(int(s), 0) + 1
        urut = sorted(suara, key=suara.get, reverse=True)
        return urut[0] if urut and (len(urut) == 1 or suara[urut[0]] > suara[urut[1]]) else None

    def _baris_diam(self):
        """Baris sesudah angkanya berhenti berubah, atau []."""
        lama = None
        for _ in range(6):
            a = self.m._frame()
            if a is None or not self._di_harga(a):
                return []
            kini = self.baris(a)
            if kini == lama:
                break
            lama = kini
            self.m.jam.sleep(0.15)
        return kini

    def _samakan(self, b):
        """Ketuk - atau + sampai sama dengan acuan. True kalau hasilnya pas."""
        m, langkah, diam = self.m, None, 0
        awal = b["harga"]
        for _ in range(8):
            beda = b["acuan"] - b["harga"]
            if not beda:
                m.catat(f"harga jual Rp{awal} jadi Rp{b['harga']}")
                return True
            if langkah and abs(beda) * 2 <= langkah:
                return False                # langkah tombolnya tidak bisa lebih dekat lagi
            # Satu ketukan dulu untuk tahu besar langkahnya.
            n = min(20, max(1, abs(beda) // langkah)) if langkah else 1
            for _ in range(n):
                m.hp.ketuk(1425 if beda > 0 else 1254, b["y"])
                m.jam.sleep(0.12)
            m.jam.sleep(0.25)
            # Tinggi kartunya ikut berubah begitu tulisan "lebih murah" hilang, jadi barisnya bisa bergeser.
            baru = [q for q in self._baris_diam() if q["acuan"] == b["acuan"] and abs(q["y"] - b["y"]) < 90]
            if not baru:
                return False
            baru.sort(key=lambda q: abs(q["y"] - b["y"]))
            geser = abs(baru[0]["harga"] - b["harga"])
            if geser:
                langkah = geser // n if langkah is None else langkah
            else:
                diam += 1
                if diam >= 2:
                    return False
            b = baru[0]
        return False

    def _gulung(self, a, arah):
        """1 = ke bawah, -1 = ke atas. Frame barunya, atau None kalau sudah mentok."""
        y = (860, 420) if arah > 0 else (330, 900)
        self.m.hp.seret(1090, y[0], 1090, y[1], 600 if arah > 0 else 200)
        r = lambda f: f[215:930:7, 940:1460:7].astype(np.int16)
        b = None
        for _ in range(7):
            self.m.jam.sleep(0.2)
            c = self.m._frame()
            if c is None or not self._di_harga(c):
                return None
            if b is not None and np.abs(r(b) - r(c)).mean() < 1:
                break
            b = c
        return None if np.abs(r(c) - r(a)).mean() < 2 else c

    def _buka(self):
        m, tunggu = self.m, self.m.belanja._tunggu
        a = m._frame()
        if a is None or not self._hp_terbuka(a):
            m.hp.ketuk(*self.IKON_HP)
            a = tunggu(self._hp_terbuka, 4)
        if a is None:
            return False
        if self._di_harga(a):
            return True
        m.jam.sleep(0.4)                    # HP-nya masih bergerak naik
        m.hp.ketuk(*self.APLIKASI)
        return tunggu(self._di_harga, 4) is not None

    def kerja(self, jumlah=None):
        """jumlah: banyaknya label rak yang salah. None: dipanggil dari keluhan pembeli, semua barang diperiksa."""
        m, mulai, pas = self.m, self.m.jam.time(), 0
        m.status = "menyamakan harga jual"
        m.catat(f"{jumlah or 'ada'} harga tidak sama dengan pasaran, buka Harga Jual")
        self.terbuka = terbuka = False
        try:
            if jumlah is None:              # tombol di popup keluhan bisa langsung membuka HP-nya
                m.belanja._tunggu(self._hp_terbuka, 2.5)
            self.terbuka = terbuka = self._buka()
            if terbuka:
                pas = self._semua(jumlah or 999, mulai + self.LAMA)
        finally:
            for _ in range(5):
                a = m._frame()
                if a is None or not self._hp_terbuka(a):
                    break
                m.hp.ketuk(*self.TUTUP)
                m.jam.sleep(0.7)
            beres = pas or jumlah is None and terbuka
            self.gagal = 0 if beres else self.gagal + 1
            # Yang masih kelewat langsung dicari lagi: labelnya di rak tetap hijau atau oranye.
            self.lagi = m.jam.time() + (3 if beres else min(300, 10 * 2 ** min(self.gagal, 5)))
            if not beres:
                m.catat("harga jual belum bisa disamakan" if terbuka else "aplikasi Harga Jual tidak terbuka")

    def _semua(self, jumlah, batas):
        """Dua putaran. Yang kedua gulungannya digeser setengah: baris yang tadi terpotong jadi utuh."""
        pas = self._sekali(jumlah, batas, False)
        if pas < jumlah and (jumlah < 999 or self.kabur) and self.m.jalan and self.m.jam.time() < batas:
            pas += self._sekali(jumlah - pas, batas, True)
        return pas

    def _sekali(self, jumlah, batas, tengah):
        m, pas, self.kabur = self.m, 0, 0
        a = m._frame()
        for _ in range(8):                  # daftar mulai dari paling atas
            b = self._gulung(a, -1) if a is not None else None
            if b is None:
                break
            a = b
        if tengah:
            m.hp.seret(1090, 760, 1090, 610, 500)
            m.jam.sleep(0.5)
        for _ in range(16):
            coba = {}
            while m.jalan and m.jam.time() < batas:
                kini = self._baris_diam()
                b = next((b for b in kini if b["harga"] != b["acuan"] and coba.get(b["acuan"], 0) < 4), None)
                if b is None:
                    self.kabur += sum(b["harga"] is None for b in kini)
                    break
                coba[b["acuan"]] = coba.get(b["acuan"], 0) + 1
                pas += self._samakan(b)
            if pas >= jumlah or not m.jalan or m.jam.time() >= batas:
                break
            a = m._frame()
            if a is None or self._gulung(a, 1) is None:
                break
        return pas
