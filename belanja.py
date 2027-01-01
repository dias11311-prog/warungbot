"""Restock lewat HP dalam game: STOK > Belanja lewat HP > Checkout > Bayar.

Hanya memakai saldo di dalam game (neobank). Koordinat dalam skala 2000x900.
"""
import os
import re
from collections import Counter

import numpy as np

from baca import potongan
from layar import abu, cari_teks
from minigame import kuning, potong

KARTU_X = (351, 675, 1000, 1323)
ONGKIR = 10000
TIAP = 5                         # tombol +5
KURANG, TAMBAH, TAMBAH5 = 36, 216, 277   # jarak tombol dari tepi kiri kartu
# Daftar barang, piksel layar 2400x1080: tombol baris pertama, jarak antarbaris, bilah gulung saat paling atas.
BARIS0, JARAK, BILAH0 = 440, 265.6, 271
BILAH1 = 783                     # ujung bawah bilah gulung waktu daftarnya sudah mentok
SEKALI = 270                     # paling jauh sekali geser di toko: satu baris
SEKALI_HARGA = 360               # di Harga Jual: setengah layar


def batas_isi(cfg):
    """Stok paling banyak yang masih diisi: batas belanja, atau lebih kalau pemain mau yang hampir habis ikut."""
    return min(max(cfg["restock_batas"], cfg["restock_ikut"]), cfg["restock_jumlah"] - 1)


def rencana(kartu, anggaran, cfg, promo=0):
    """Isi "beli" tiap kartu: kekurangannya saja supaya TOTAL stok jadi `restock_jumlah` (diskon lebih banyak).

    Hanya yang stoknya sudah sampai batas. Yang masih banyak dibiarkan, supaya uangnya tidak habis sekali belanja.
    promo: belanja promo harian, yang diskonnya 15% ke atas ditambah segini asal stoknya di bawah `restock_promo_maks`.
    """
    pilih, batas_stok = [], batas_isi(cfg)
    for k in kartu:
        k["beli"] = k["target"] = 0
        borong = k["stok"] + promo if promo and k["diskon"] >= 15 and k["stok"] < cfg["restock_promo_maks"] else 0
        if k["stok"] > batas_stok and not borong:
            continue
        n = cfg["restock_jumlah"]
        if k["diskon"]:
            # Promo cuma boleh menambah: target biasa yang sudah dinaikkan pemain jangan malah turun.
            n = max(n, cfg["restock_diskon_besar"] if k["diskon"] >= 15 else cfg["restock_diskon_kecil"])
        k["target"] = min(borong if k["stok"] > batas_stok else max(n, borong), k["maks"])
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
        self.kirim = self.kotak = 0.0   # kapan pesanan dibayar; kapan kotak "Menunggu barang dikirim kurir" terakhir terlihat
        self.kilat, self.mogok, self.tempo, self.buram = None, 0, 0.05, 0      # sentuhan langsung; lama satu ketukan
        self.dilihat = []               # (stok, sedang dikirim) tiap barang di toko
        self.incar, self.tak_dijual = {}, {}            # rak yang tadi menipis; yang sudah diurus dan belum bertambah
        self.calon, self.naik, self.kosong = {}, {}, {}  # sejak kapan menipis; kali terlihat bertambah; kali tidak bisa dibeli
        self.dibeli = []                # stok barang yang masuk keranjang
        self.promo = False              # belanja kali ini sekalian memborong promo harian
        self.promo_jenis = self.promo_gagal = self.ganti_hari = 0
        self.promo_hari, self.promo_kini, self.promo_jam, self.promo_kapan = None, None, 0, -1e9
        self.berkas = os.path.join(getattr(mesin, "folder", ""), "promo.npz")
        try:
            with np.load(self.berkas) as d:
                self.promo_hari, self.promo_jam, self.promo_kapan = d["hari"], int(d["jam"]), float(d["kapan"])
        except (OSError, ValueError, KeyError):
            pass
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
                    if n < 0.5 and tinggi < k.shape[1] < tinggi * 1.6:     # "1/" menempel jadi satu
                        c, n = self._belah(k, daftar)
                    s += c if c and n >= 0.5 else "?" * len(c or "?")
                    nilai += [n] * len(c or "?")
            c = re.search(pola, s)
            if c:
                n = float(np.mean(nilai[c.start():c.end()]))
                if n > terbaik[0]:
                    terbaik = (n, c)
        return terbaik[1]

    def _belah(self, k, daftar):
        """Dua huruf yang menempel -> (teksnya, kemiripan yang paling jelek dari keduanya)."""
        P, terbaik = self.m.bawaan.pembaca, ("??", 0.0)
        for x in range(4, k.shape[1] - 3):
            for miring in (0, 3):               # garis miring condong ke kanan: potongannya ikut condong
                kolom = np.arange(k.shape[1]) + miring * (np.arange(k.shape[0])[:, None] / k.shape[0] - 0.5)
                kiri, kanan = (P._paling_mirip(q, daftar, 0.45) for q in (k & (kolom < x), k & (kolom >= x)))
                if kiri[0] and kanan[0]:
                    terbaik = max(terbaik, (kiri[0] + kanan[0], min(kiri[1], kanan[1])), key=lambda q: q[1])
        return terbaik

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

    def tombol_kartu(self, a):
        """[(x kartu, y atas tombol +/+5 dalam piksel layar)] yang tombolnya menyala dan tulisannya tidak terpotong."""
        hasil = []
        for x in KARTU_X:
            r = a[:830, round((x + 194) * 1.2):round((x + 300) * 1.2)].astype(np.int16)
            # Seluruh lebar kedua tombol, bukan satu kolom: satu kolom gampang meleset sepiksel lalu barangnya kelewat.
            ys = np.flatnonzero(((r[..., 0] > 225) & (np.abs(r[..., 1] - 205) < 28) & (r[..., 2] < 125)).mean(1) > 0.4)
            ys = ys[ys > 255]
            for q in np.split(ys, np.flatnonzero(np.diff(ys) > 12) + 1) if len(ys) else []:
                if q[-1] - q[0] >= 44 and q[0] >= 362:
                    hasil.append((x, int(q[0])))
        return hasil

    def kartu(self, a, titik=None):
        """Isi tiap kartu yang terlihat. Yang tulisannya tidak terbaca dihitung di `self.buram`."""
        b, hasil, self.buram = self.m.bawaan, [], 0
        for x, atas in self.tombol_kartu(a) if titik is None else titik:
            y0 = atas / 1.2 + 4
            s, dikirim = self._stok(potong(a, x + 126, y0 - 30, x + 310, y0 - 3).max(2))
            diskon = self._promo(potong(a, x + 92, y0 - 53, x + 310, y0 - 30))
            # Di tampilan baru baris promonya selalu disediakan, jadi harganya 30 piksel lebih atas.
            harga = next((h for h in (b.rupiah(potong(a, x + 92, y0 - 53 - n, x + 310, y0 - 30 - n).max(2) > 150,
                                               "nunito") for n in (24 if diskon else 0, 30)) if h), None)
            k = {"x": x, "y": y0 + 23, "harga": harga, "diskon": diskon}
            k["qty"] = self._qty(a, k)
            if s and self._janggal(int(s[1])):
                s = None
            if s and harga and k["qty"] is not None:
                hasil.append({**k, "stok": int(s[1]) + dikirim, "asli": int(s[1]), "maks": int(s[2])})
            else:
                self.buram += 1
        return sorted(hasil, key=lambda k: (round(k["y"] / 60), k["x"]))

    def _janggal(self, n):
        """Jauh lebih sedikit daripada yang paling tipis di rak: angka depannya tidak terbaca ("23" jadi "3")."""
        rak = list(self.incar.values())
        return bool(rak) and None not in rak and n <= batas_isi(self.m.cfg) and n < min(rak) - 3

    def _qty(self, a, k):
        """Jumlah di keranjang sebuah kartu, None kalau tidak terbaca."""
        s = self.m.bawaan.angka(potong(a, k["x"] + 95, k["y"] - 11, k["x"] + 155, k["y"] + 11).max(2) > 110, "nunito")
        return int(s) if s.isdigit() else None

    def bilah(self, a):
        """(atas, panjang) bilah gulung di kanan daftar, atau None."""
        t = a[262:832, 1969:1977].astype(np.int16).mean(2).min(1) > 95
        tepi = np.flatnonzero(np.diff(np.concatenate(([0], t, [0]))))
        if not len(tepi):
            return None
        y0, y1 = max(zip(tepi[::2], tepi[1::2]), key=lambda q: q[1] - q[0])
        return (int(y0) + 262, int(y1 - y0)) if 40 < y1 - y0 < 500 else None

    # ---------- langkah ----------
    def perlu(self, a):
        if not self.m.cfg["restock"] or self.m.jam.time() < self.lagi:
            return False
        # Yang menipis selagi kurir di jalan diisi bareng sesudah kurirnya sampai: sekali ongkir.
        self.promo = self._perlu_promo(a)
        return not self.menunggu_kurir(a) and bool(self.perlu_dibeli(a) or self.promo)

    def _perlu_promo(self, a):
        """Promo 15% ke atas dibeli sekali tiap hari game. True kalau hari ini belum.

        Salah mengira hari berganti berarti belanja dobel, jadi tanggalnya harus tiga kali terbaca beda, dan jamnya
        sudah mundur (pagi lagi) atau belanja promonya memang sudah lama lewat.
        """
        if not self.m.cfg["restock_promo_harian"]:
            return False
        h = self.m.harian
        jam, k = h.jam(a), h.tanggal(a, True)
        if jam is None or k is None:
            return False
        if self.promo_hari is not None and h._tanggal_sama(self.promo_hari, k):
            self.ganti_hari = 0
            return False
        if self.promo_hari is not None and jam >= self.promo_jam and self.m.jam.time() - self.promo_kapan < 600:
            return False
        self.ganti_hari += 1
        self.promo_kini = k, jam
        return self.ganti_hari >= 3

    def _promo_beres(self):
        """Promo hari ini sudah diurus. Diingat di berkas, supaya bot yang dinyalakan ulang tidak membeli lagi."""
        (self.promo_hari, self.promo_jam), self.promo_kapan = self.promo_kini, self.m.jam.time()
        self.promo, self.promo_gagal, self.ganti_hari = False, 0, 0
        try:
            with open(self.berkas + ".baru", "wb") as f:
                np.savez_compressed(f, hari=self.promo_hari, jam=self.promo_jam, kapan=self.promo_kapan)
            os.replace(self.berkas + ".baru", self.berkas)
        except OSError:
            pass

    def perlu_dibeli(self, a):
        """Yang menipis dan memang dijual di Belanja Online. Roti dan jamu, misalnya, tidak ada di sana:
        kalau ikut dihitung, bot bolak-balik membuka toko sementara barang lain keburu habis."""
        kini, tipis = self.m.jam.time(), self.menipis(a)
        sisa = {t: self.sisa(a, *t) for t in tipis}
        for t, (n, sampai) in list(self.tak_dijual.items()):
            # Stoknya bertambah (kurir datang, ada yang mengisi), atau sudah lama: boleh dicoba lagi.
            # Bertambahnya harus terlihat dua kali: angka di rak sesekali salah baca ("11" jadi "41").
            k = sisa[t] if t in sisa else self.sisa(a, *t)
            self.naik[t] = self.naik.get(t, 0) + 1 if k is not None and n is not None and k > n else 0
            if kini > sampai or self.naik[t] >= 2:
                del self.tak_dijual[t], self.naik[t]
        # Yang menipis juga harus terlihat dua kali, berselang sedikitnya dua detik.
        self.calon = {t: self.calon.get(t, kini) for t in tipis}
        self.incar = {t: n for t, n in sisa.items() if t not in self.tak_dijual and kini - self.calon[t] >= 2}
        return list(self.incar)

    def _ingat_hasil(self):
        """Sesudah toko selesai dilihat: barang yang tadi menipis tidak membuka HP lagi sampai stoknya bertambah.

        Yang dibeli tinggal menunggu kurir. Yang ternyata tidak bisa dibeli dicek lagi makin lama makin jarang.
        """
        kini, dibeli = self.m.jam.time(), Counter(self.dibeli)
        for t, n in self.incar.items():
            if n is not None and dibeli[n]:
                dibeli[n] -= 1
                self.kosong.pop(t, None)
                lama = 300
            else:
                self.kosong[t] = self.kosong.get(t, 0) + 1
                lama = min(1800, 300 * 2 ** (self.kosong[t] - 1))
            if self.tak_dijual.get(t, (0, 0))[1] < kini + lama:
                self.tak_dijual[t] = (n, kini + lama)

    def _tandai_tak_dijual(self):
        """Barang rak yang menipis tapi stoknya tidak ada di daftar toko. Jam game berhenti selama HP terbuka,
        jadi angkanya di toko pasti sama dengan di rak. True kalau ada."""
        m = self.m
        if self.ragu or not self.dilihat:
            return False                        # ada kartu yang tidak terbaca: bisa jadi justru itu barangnya
        di_toko = {asli for asli, _ in self.dilihat}
        titik = [t for t, n in self.incar.items() if n is not None and n not in di_toko]
        for t in titik:
            self.tak_dijual[t] = (self.incar[t], m.jam.time() + 1800)
        if titik:
            nama = [n for n, t in m.peta.items() if tuple(t) in titik]
            m.catat((" dan ".join(nama) or "ada barang yang") + " menipis tapi tidak dijual di Belanja Online, isi sendiri", True)
        return bool(titik)

    def menunggu_kurir(self, a=None):
        """True selama belanjaan terakhir belum sampai. a None: hanya dari waktunya, layarnya sedang tertutup popup."""
        m, kini = self.m, self.m.jam.time()
        if a is not None:
            if m.bawaan.cari_judul(a, "menunggu kurir", 6, 10):
                self.kotak, self.kirim = kini, self.kirim or kini
                return True
            # Kurirnya sampai: muncul kotak "Stok masuk", atau kotak menunggunya sudah hilang.
            if m._kotak_stok(a) or self.kotak >= self.kirim > 0 and kini - self.kotak > 4:
                self.kirim = 0.0
        if self.kirim and kini - self.kirim > m.cfg["restock_tunggu_kurir"]:
            self.kirim = 0.0
        return self.kirim > 0

    def _tunggu(self, syarat, detik=5):
        """Frame pertama yang memenuhi syarat(frame), atau None."""
        batas = self.m.jam.time() + detik
        a = None
        while self.m.jalan and self.m.jam.time() < batas:
            self.m.jam.sleep(0.08)
            a = self.m._frame()
            if a is not None and syarat(a):
                return a
            if a is not None and self.m.modul[0].menunggu(a):
                return None
        return None

    # Sentuhan langsung sekitar sepuluh kali sedetik; `input` harus menyalakan program Java untuk tiap ketukan.
    def _siapkan_jari(self):
        self.kilat = self.mogok < 3 and self.m.hp.siap_jari() in ("langsung", "terbalik")

    def cara_biasa(self):
        """Sentuhan langsung tidak sampai ke game. Tiga kali begitu: tidak dicoba lagi sampai bot dinyalakan ulang."""
        self.mogok += bool(self.kilat)
        self.kilat = False

    def ketuk_banyak(self, titik):
        """Ketuk sederet titik (piksel layar) secepat yang masih diterima game."""
        hp, jam = self.m.hp, self.m.jam
        if not self.kilat:
            for i in range(0, len(titik), 12):
                hp.ketuk_banyak(titik[i:i + 12], 0.05)
            return
        for x, y in titik:
            hp.jari_turun(0, x, y)
            jam.sleep(self.tempo)
            hp.jari_naik(0)
            jam.sleep(self.tempo * 0.8)

    def _ketuk(self, x, y):
        self.ketuk_banyak([(x * 1.2, y * 1.2)])

    def _seret(self, dy, lempar=False):
        """Geser isi daftar `dy` piksel ke atas (negatif: ke bawah). Tanpa dilempar, berhenti tepat di bawah jari."""
        hp, jam = self.m.hp, self.m.jam
        y0 = 790 if dy > 0 else 300
        y1 = min(1000, max(130, y0 - dy))
        if not self.kilat:
            hp.seret(1190, y0, 1190, y1, 180 if lempar else 600)
            return
        n = 5 if lempar else 22
        hp.jari_turun(0, 1190, y0)
        for i in range(1, n + 1):
            jam.sleep(0.012 if lempar else 0.015)
            t = i / n
            hp.jari_geser(0, 1190, y0 + (y1 - y0) * (t if lempar else 1 - (1 - t) ** 2))
        if not lempar:
            jam.sleep(0.1)                              # jarinya diam dulu supaya daftarnya tidak meluncur
        hp.jari_naik(0)

    def _diam(self):
        """Frame sesudah daftarnya berhenti bergerak, atau None."""
        r = lambda f: f[270:820:7, 420:1980:9].astype(np.int16)
        a = None
        for _ in range(9):
            b = self.m._frame()
            if b is None:
                return None
            if a is not None and np.abs(r(a) - r(b)).mean() < 1:
                return b
            a = b
        return a

    def _ke_atas(self, a):
        """Game mengingat posisi daftar terakhir, padahal barang yang menipis ada di paling atas."""
        r = lambda f: f[330:830:9, 420:1980:9].astype(np.int16)
        for _ in range(8):
            t = self.bilah(a)
            if t and t[0] <= BILAH0 + 3:
                break
            for _ in range(3):
                self._seret(-600, True)
                self.m.jam.sleep(0.04)
            b = self._diam()
            if b is None:
                break
            sama = np.abs(r(b) - r(a)).mean() < 2
            a = b
            if sama and not t:
                break
        return a

    def _isi_halaman(self, a, kartu, anggaran):
        """Lengkapi kartu-kartu ini. (jumlah yang ditambah, sisa anggaran)"""
        m, awal = self.m, [k["qty"] for k in kartu]
        rencana(kartu, anggaran, m.cfg, m.cfg["restock_promo_harian"] if self.promo else 0)
        for k in kartu:
            k["mau"] = k["qty"] + k["beli"]
        for _ in range(5):
            # Dua kali diketuk angkanya tetap: jangan diteruskan, bisa jadi cuma angkanya yang salah baca.
            beda = [k for k in kartu if k["qty"] != k["mau"] and k.get("diam", 0) < 2 and "buta" not in k]
            if not beda or not m.jalan:
                break
            lama, titik = [k["qty"] for k in beda], []
            for k in beda:
                n = k["mau"] - k["qty"]
                self.diketuk += n
                tombol = [TAMBAH5] * (n // TIAP) + [TAMBAH] * (n % TIAP) if n > 0 else [KURANG] * -n
                titik += [((k["x"] + dx) * 1.2, k["y"] * 1.2) for dx in tombol]
            self.ketuk_banyak(titik)
            jelas = self._tunggu_qty(beda, lama)
            for k, q in zip(beda, lama):
                k["diam"] = k.get("diam", 0) + 1 if k["qty"] == q else 0
            self.ragu |= not jelas
            if self.kilat and any(k["qty"] != k["mau"] and "buta" not in k for k in beda):
                if all(k["qty"] == q for k, q in zip(beda, lama)):
                    self.cara_biasa()
                    for k in beda:
                        k["diam"] = 0
                else:
                    self.tempo = min(0.12, self.tempo * 1.4)     # ada yang hilang: sedikit lebih pelan
        self.kurang |= any(k["stok"] + k["qty"] < k["target"] for k in kartu)
        self.promo_jenis += self.promo and sum(k["diskon"] >= 15 and k["qty"] > q for k, q in zip(kartu, awal))
        self.dibeli += [k["asli"] for k, q in zip(kartu, awal) if k["qty"] > q]
        tambah = [k["qty"] - q for k, q in zip(kartu, awal)]
        return sum(tambah), anggaran - sum(n * k["harga"] for n, k in zip(tambah, kartu))

    def _tunggu_qty(self, kartu, lama):
        """Isi "qty" begitu sampai ke yang dimau, atau sesudah angkanya lama tidak berubah. True kalau terbaca semua.

        Layar bisa telat: mengoreksi selagi angkanya masih naik berarti menambah dobel. Begitu juga kalau angkanya tidak
        terbaca, jadi kartu itu ditandai "buta" dan tidak diketuk lagi: kurang beberapa lebih murah daripada dobel.
        """
        m = self.m
        mulai = berubah = m.jam.time()
        akhir, pernah = None, [(None, 0.0)] * len(kartu)     # angka terakhir yang terbaca, dan kapan
        while m.jalan and m.jam.time() - mulai < 4:
            m.jam.sleep(0.05)
            a = m._frame()
            kini = [self._qty(a, k) if a is not None else None for k in kartu]
            t = m.jam.time()
            pernah = [(q, t) if q is not None else lalu for q, lalu in zip(kini, pernah)]
            if all(q == k["mau"] for (q, _), k in zip(pernah, kartu)):
                break
            if kini != akhir:
                akhir, berubah = kini, t
            elif t - berubah > (0.7 if kini != lama else 1.2):
                break
        for k, (q, t) in zip(kartu, pernah):
            if q is not None and (q == k["mau"] or m.jam.time() - t < 1):
                k["qty"] = q
            else:
                k["buta"] = True
        return not any("buta" in k for k in kartu)

    def _semua_ketemu(self):
        """Semua angka stok yang tadi menipis di rak sudah terlihat di toko."""
        return not Counter(self.incar.values()) - Counter(asli for asli, _ in self.dilihat)

    def _isi_keranjang(self, a, anggaran):
        """Dari baris teratas ke bawah, paling jauh satu baris sekali geser.

        Letak tiap kartu dihitung dari bilah gulung. Yang dicentang kartunya, bukan barisnya, supaya kartu yang
        tertutup sesaat masih diisi waktu terlihat lagi.
        """
        total, self.diketuk, self.dilihat, self.dibeli = 0, 0, [], []
        self.promo_jenis = 0
        self.kurang = self.ragu = False
        batas = batas_isi(self.m.cfg)
        if self.promo:                                  # promo dilihat sampai stok yang lebih banyak
            batas = max(batas, self.m.cfg["restock_promo_maks"] - 1)
        beres, kartu_beres, coba, ulang, geser, macet, lewat = set(), set(), {}, {}, 0.0, 0, set()
        mentok = False
        for _ in range(60):
            if not self.m.jalan or a is None:
                self.ragu = True
                break
            t = self.bilah(a)
            if t:
                geser = (t[0] - BILAH0) * 585 / t[1]
            tombol = self.tombol_kartu(a)
            if tombol:                                  # dirapikan ke kelipatan jarak baris
                y = min(q[1] for q in tombol)
                geser += (BARIS0 + JARAK * round((y + geser - BARIS0) / JARAK)) - (y + geser)
            nomor = lambda y: round((y + geser - BARIS0) / JARAK)
            kerja = [q for q in tombol if (nomor(q[1]), q[0]) not in kartu_beres]
            if kerja:
                kartu, baris = self.kartu(a, kerja), {nomor(q[1]) for q in kerja}
                buram = self.buram
                n, anggaran = self._isi_halaman(a, kartu, anggaran)
                total += n
                for b in baris:
                    coba[b] = coba.get(b, 0) + 1
                for k in kartu:
                    c = nomor((k["y"] - 27) * 1.2), k["x"]
                    if c not in kartu_beres:
                        kartu_beres.add(c)
                        self.dilihat.append((k["asli"], k["stok"] > k["asli"]))
                # Ada kartu yang tertutup gambar melayang: dibaca lagi, yang sudah pas tidak ditambah.
                if buram and max(coba[b] for b in baris) < 4:
                    self.m.jam.sleep(0.15)
                    a = self.m._frame()
                    continue
                if buram:
                    self.ragu = True
                    kartu_beres |= {(nomor(q[1]), q[0]) for q in kerja}
                self.ragu |= any(r < min(baris) for r in lewat)     # baris yang tadi dilewati ternyata bukan ujung daftar
                beres |= baris
                # Daftar urut dari stok paling sedikit: berhenti begitu satu halaman di atas batas semua, asal
                # yang menipis di rak sudah ketemu semua.
                if kartu and not buram and min(k["asli"] for k in kartu) > batas and self._semua_ketemu():
                    break
            # Kartu sebaris ada empat. Kurang dari itu: ujung daftar, atau ada yang tertutup sesaat. Dilihat lagi dulu.
            bolong = [b for b in {nomor(q[1]) for q in tombol} if sum(c[0] == b for c in kartu_beres) < 4]
            if bolong and min(ulang.get(b, 0) for b in bolong) < 3:
                for b in bolong:
                    ulang[b] = ulang.get(b, 0) + 1
                self.m.jam.sleep(0.15)
                a = self.m._frame()
                continue
            cari = next(i for i in range(99) if i not in beres)
            dy = BARIS0 + JARAK * cari - geser - 455
            if abs(dy) < 60:
                # Baris itu sudah di depan mata tapi tombolnya tidak ada: terkunci, atau cuma tertutup sesaat.
                coba[cari] = coba.get(cari, 0) + 1
                if coba[cari] < 4:
                    self.m.jam.sleep(0.2)
                    a = self.m._frame()
                    continue
                beres.add(cari)
                lewat.add(cari)
                continue
            dy = max(-SEKALI, min(SEKALI, dy))
            # Bilahnya sudah di ujung: dipastikan dengan satu geseran saja. Gambarnya tidak bisa dijadikan patokan,
            # karena animasi atau gambar melayang di atas daftar membuatnya terlihat masih bergerak.
            ujung = bool(t) and sum(t) >= BILAH1 - 4
            if dy > 0 and ujung and mentok:
                break
            self._seret(dy)
            mentok = dy > 0 and ujung
            b = self._diam()
            if b is None:
                self.ragu = True
                break
            baru = self.bilah(b)
            r = lambda f: f[330:830:9, 420:1980:9].astype(np.int16)
            diam = abs(baru[0] - t[0]) <= 1 if t and baru else np.abs(r(b) - r(a)).mean() < 2
            macet = macet + 1 if diam else 0
            if macet >= 2:
                break                                   # sudah mentok
            if not t and not macet:
                geser += dy
            a = b
        # Baris di tengah daftar yang kartunya tidak pernah genap: ada yang tidak terbaca.
        self.ragu |= any(sum(c[0] == b for c in kartu_beres) < 4 for b in beres - lewat - {max(beres - lewat, default=0)})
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
            m.jam.sleep(0.5)

    def kerja(self, dialog=None):
        """dialog: titik tombol "Belanja di HP" kalau dipanggil dari popup stok belum cukup."""
        m = self.m
        m.status = "restock"
        berhasil, mulai, self.terbuka, self.miskin = False, m.jam.time(), False, False
        if dialog:
            self.incar, self.promo = {}, False      # raknya tertutup popup, jadi yang menipis tidak diketahui
        try:
            berhasil = self._belanja(dialog)
        finally:
            kini = m.jam.time()
            # Gagal biasanya karena popup atau layar telat: segera dicoba lagi. Stok habis lebih mahal daripada mencoba.
            self.gagal = 0 if berhasil else self.gagal + 1
            self.lagi = kini + (3 if berhasil == "tidak perlu" else 30 if berhasil else 600 if self.miskin else min(300, 8 * 2 ** min(self.gagal, 6)))
            if berhasil:
                self._ingat_hasil()
            if self.promo:
                self.promo_gagal += not berhasil
                if berhasil or self.miskin or self.promo_gagal >= 3:
                    self._promo_beres()
            if berhasil == "dibayar":
                self.kirim = kini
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
        nama = {tuple(t): n for n, t in m.peta.items()}
        isi = ", ".join(f"{nama.get(t, 'barang rak')} {'?' if n is None else n}" for t, n in list(self.incar.items())[:5])
        if len(self.incar) > 5:
            isi += f", dan {len(self.incar) - 5} lagi"
        m.catat("stok menipis, buka belanja" + (f": {isi}" if isi else "") if isi or not self.promo else "cek promo hari ini di Belanja Online")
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
        for _ in range(3):
            m.jam.sleep(0.15)
            a = m._frame()
            if a is not None and self._di(judul)(a):
                return a
            k = [q for q in (b.kotak_kuning(a) if a is not None else []) if q[2] - q[0] > 260 and q[1] > 500]
            if k:
                x0, y0, x1, y1 = max(k, key=lambda q: q[1])
                self.ketuk_banyak([((x0 + x1) // 2, (y0 + y1) // 2)])
            a = self._tunggu(self._di(judul), 2)        # tidak pindah halaman: ketukannya hilang, ulangi
            if a is not None:
                return a
        m.catat("halaman bayar tidak mau lanjut, restock dibatalkan", True)
        return None

    def _belanja(self, dialog=None):
        m, b = self.m, self.m.bawaan
        self._siapkan_jari()
        self.terbuka = self._buka_hp(dialog)
        if not self.terbuka:
            return False
        a = self._diam()
        if a is None:
            return False
        saldo = self.saldo(a)
        if not saldo:
            m.catat("saldo tidak terbaca, restock dibatalkan", True)
            return False
        batas = min(saldo * m.cfg["restock_maks_persen_uang"] // 100, saldo - ONGKIR)
        jumlah = self._isi_keranjang(self._ke_atas(a), batas)
        for _ in range(3):                              # belanja berikutnya mulai dari atas lagi
            self._seret(-600, True)
        if not jumlah and not self.kurang:
            if self.promo:
                m.catat("hari ini tidak ada promo 15% ke atas yang bisa dibeli")
            if self.incar and any(kirim for _, kirim in self.dilihat):
                m.catat("belum perlu belanja: yang menipis sudah dikirim")
                return "dibayar"
            return "tidak perlu" if self._tandai_tak_dijual() else True
        if not jumlah:
            self.miskin = True
            m.catat("restock batal: uang belum cukup atau tidak ada yang perlu dibeli", True)
            return False
        for _ in range(3):
            self._ketuk(1585, 735)                      # Checkout
            if self._tunggu(self._di("checkout"), 2) is not None:
                break
        else:
            return False
        if self._lanjut("kurir") is None or self._lanjut("bayar?") is None:     # kurir bawaan game
            return False
        m.jam.sleep(0.25)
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
            for _ in range(3):                          # ketukannya bisa hilang: selama tombolnya masih ada, belum dibayar
                m.hp.ketuk(*b.tombol(a, ["Ya, bayar"])["Ya, bayar"])
                if self._tunggu(lambda a: b.ada_judul(a, "belanja"), 3) is not None:
                    break
                a = m._frame()
                if a is None or not b.tombol(a, ["Ya, bayar"]):
                    break
            else:
                m.catat("tombol Ya, bayar tidak mau ditekan, restock belum jadi", True)
                return False
        m.catat(f"restock {jumlah} barang, Rp{total}" + (f", {self.promo_jenis} jenis promo 15% ke atas" if self.promo else ""), True)
        self._tandai_tak_dijual()
        return "dibayar"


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
        elif kini >= m.belanja.lagi and not m.belanja.menunggu_kurir():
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
        self.langkah = {}                   # harga pasaran: besar satu ketukan, kalau ternyata lain dari biasanya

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
        """Barang yang kotaknya terlihat utuh: [{y0, y1, pas, harga, acuan}]. harga None: tidak yakin terbaca.

        Barang yang harganya beda selalu punya tulisan tambahan "3% lebih murah dari harga pasaran" di bawah baris
        "Untung". Jadi kalau baris terakhirnya masih ber-Rp, harganya sudah pas dan sisanya tidak perlu dibaca.
        """
        hasil = []
        for y0, y1 in self._kotak(a):
            if y1 - y0 < 80 or y0 < 212 or y1 > 934:
                continue
            b = {"y0": y0, "y1": y1, "pas": False, "harga": None, "acuan": None}
            hasil.append(b)
            r = a[y0 - 2:y1 + 3, 998:1226].max(2)
            tulis = self._tulisan(r)
            if len(tulis) >= 3 and self._rp_kata(tulis[-1]):
                b["pas"], b["harga"] = True, self._acuan(tulis)
                b["acuan"] = b["harga"]
                continue
            c = (y0 + y1) // 2
            harga, acuan = self._rp(a[c - 17:c + 20, 1282:1396].min(2)), self._acuan(tulis)
            # Salah baca satu angka saja bikin harga ngawur: yang jauh dari harga sekarang tidak dipercaya.
            if harga and acuan and harga != acuan and 0.2 < harga / acuan < 5:
                b["harga"], b["acuan"] = harga, acuan
        return hasil

    @staticmethod
    def _kotak(a):
        """(atas, bawah) tiap tombol + yang terlihat, termasuk yang terpotong tepi daftar."""
        k = a[200:946, 1410].astype(np.int16)
        ys = np.flatnonzero((k[:, 0] > 200) & (np.abs(k[:, 1] - 0.82 * k[:, 0]) < 16) & (k[:, 2] < 110)) + 200
        return [(int(q[0]), int(q[-1])) for q in np.split(ys, np.flatnonzero(np.diff(ys) > 3) + 1)] if len(ys) else []

    @staticmethod
    def _tulisan(r):
        """Potongan gambar tiap baris tulisan di sebuah kartu."""
        tepi = np.flatnonzero(np.diff(np.concatenate(([0], (r > 105).any(1), [0]))))
        return [r[max(0, y0 - 1):y1 + 1] for y0, y1 in zip(tepi[::2], tepi[1::2]) if y1 - y0 >= 11]

    def _rp_kata(self, t):
        """Harga di kata kedua ("Pasaran Rp3.300 (turun)", "Untung Rp950"), atau None."""
        x = np.flatnonzero((t > 90).any(0))
        for kata in np.split(x, np.flatnonzero(np.diff(x) > 5) + 1)[1:2]:
            if kata[-1] - kata[0] > 45:
                return self._rp(t[:, max(0, kata[0] - 1):kata[-1] + 2])
        return None

    def _acuan(self, tulis):
        """Harga di baris "Disarankan Rp3.500" atau "Pasaran Rp3.300": yang ber-Rp pertama, sebelum "Untung"."""
        dapat = []
        for t in tulis:
            n = self._rp_kata(t)
            if n:
                dapat.append(n)
                if len(dapat) == 2:         # dua-duanya harus terbaca, supaya untung tidak pernah dikira acuan
                    return dapat[0] if dapat[0] >= 100 else None
        return None

    def _rp(self, t):
        """Potongan "Rp3.500" (terang) -> 3500. Kata lain atau meragukan -> None.

        Huruf p sering menempel ke angka pertama, tergantung ambangnya: dicoba beberapa, diambil suara terbanyak.
        """
        t = t.astype(np.float32)
        dasar, puncak = float(np.median(t)), float(np.percentile(t, 99))
        dasar = min(dasar, float(np.percentile(t, 25)))
        suara = {}
        for bagian in (0.5, 0.6, 0.7, 0.4, 0.8):
            if len(suara) == 1 and max(suara.values()) >= 2:
                break                       # sudah dua kali terbaca sama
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

    def _langkah(self, acuan):
        """Besar satu ketukan. Di game: 100 untuk barang murah, 500 untuk yang belasan ribu ke atas."""
        return self.langkah.get(acuan, 500 if acuan >= 10000 else 100)

    def _samakan(self, a):
        """Semua harga yang beda di halaman ini diketuk sekaligus, lalu dilihat hasilnya. (jumlah yang jadi pas, yang buram)

        Ketukan yang melewati harga pasaran berhenti tepat di situ, jadi cukup tahu kira-kira berapa ketukan.
        """
        m, coba, awal, jadi, buram, mogok = self.m, {}, {}, [], 0, 0
        kartu = self.baris(a)
        self.akhir = a
        for kali in range(9):
            beda = [b for b in kartu if b["harga"] and not b["pas"] and coba.get(b["acuan"], 0) < 7]
            buram = sum(not b["pas"] and not b["harga"] for b in kartu)
            if not beda and (not buram or kali > 2) or not m.jalan:
                break
            titik = []
            # Dari bawah: kartu yang sudah pas menyusut, dan yang ikut bergeser cuma kartu-kartu di bawahnya.
            for b in reversed(beda):
                k = coba[b["acuan"]] = coba.get(b["acuan"], 0) + 1
                n = abs(b["acuan"] - b["harga"])
                n = 1 if k > 4 else min(25, -(-n // self._langkah(b["acuan"])))
                b["ketuk"] = n
                titik += [(1425 if b["acuan"] > b["harga"] else 1254, b["y0"] + 40)] * n
            if titik:
                m.belanja.ketuk_banyak(titik)
            lama, kartu, tetap = kartu, None, 0
            for _ in range(5):              # layarnya bisa telat: dilihat sampai pas semua atau tidak berubah lagi
                m.jam.sleep(0.1)
                a = m._frame()
                if a is None or not self._di_harga(a):
                    return jadi, buram
                self.akhir = a
                akhir, kartu = kartu, self.baris(a)
                tetap = tetap + 1 if kartu == akhir else 0
                if all(b["pas"] for b in kartu) or tetap:
                    break
            gerak = False
            for b in beda:
                kini = [q for q in kartu if q["acuan"] == b["acuan"]]
                lain = [q for q in kini if not q["pas"]]
                if not lain:
                    gerak = True
                    if len(kini) >= sum(q["acuan"] == b["acuan"] for q in lama):
                        jadi.append((awal.setdefault(b["acuan"], b["harga"]), b["acuan"]))
                    continue
                awal.setdefault(b["acuan"], b["harga"])
                geser = abs(min(lain, key=lambda q: abs(q["y0"] - b["y0"]))["harga"] - b["harga"])
                gerak |= geser > 0
                if geser:
                    self.langkah[b["acuan"]] = next((n for n in (50, 100, 200, 250, 500, 1000, 2500) if n >= geser / b["ketuk"]),
                                                    5000)
            mogok = 0 if gerak or not beda else mogok + 1
            if mogok >= 2 and m.belanja.kilat:
                m.belanja.cara_biasa()
            elif mogok >= 4:
                break
        return jadi, buram

    def _diam(self):
        """Frame sesudah daftarnya berhenti bergerak, atau None."""
        r = lambda f: f[215:930:7, 940:1460:7].astype(np.int16)
        a = None
        for _ in range(9):
            b = self.m._frame()
            if b is None or not self._di_harga(b):
                return None
            if a is not None and np.abs(r(a) - r(b)).mean() < 1:
                return b
            a = b
        return a

    def _seret(self, dy, lempar=False):
        """Geser isi daftar `dy` piksel ke atas (negatif: ke bawah)."""
        hp, jam = self.m.hp, self.m.jam
        y0 = 900 if dy > 0 else 300
        y1 = min(1000, max(70, y0 - dy))
        if not self.m.belanja.kilat:
            hp.seret(1090, y0, 1090, y1, 180 if lempar else 600)
            return
        n = 5 if lempar else 22
        hp.jari_turun(0, 1090, y0)
        for i in range(1, n + 1):
            jam.sleep(0.012 if lempar else 0.015)
            t = i / n
            hp.jari_geser(0, 1090, y0 + (y1 - y0) * (t if lempar else 1 - (1 - t) ** 2))
        if not lempar:
            jam.sleep(0.1)
        hp.jari_naik(0)

    @staticmethod
    def _tergeser(a, b):
        """Isi daftar naik berapa piksel dari gambar a ke b (bisa negatif), atau None kalau tidak ketemu."""
        p, q = (f[212:934, 998:1460:3].astype(np.float32).mean(2) for f in (a, b))
        nilai = []
        for s in range(-620, 621):
            k, l = (p[s:], q[:len(q) - s]) if s >= 0 else (p[:s], q[-s:])
            nilai.append((float(np.abs(k[::9] - l[::9]).mean()), abs(s), s))
        n, _, s = min(nilai)
        return s if n < 6 else None

    def _ke_atas(self, a):
        for _ in range(8):
            for _ in range(2):
                self._seret(-650, True)
                self.m.jam.sleep(0.04)
            self.m.jam.sleep(0.15)
            b = self.m._frame()
            if b is None or not self._di_harga(b):
                return None
            if self._tergeser(a, b) == 0:
                break
            a = self._diam()
            if a is None:
                return None
        return a

    def _gulung(self, a, dy):
        """Gulung `dy` piksel. (frame barunya, tergeser berapa), frame None kalau layarnya ganti."""
        self._seret(dy)
        self.m.jam.sleep(0.05)
        b = self.m._frame()
        if b is None or not self._di_harga(b):
            return None, None
        s = self._tergeser(a, b)
        if s is None or not abs(dy) - 26 <= abs(s) <= abs(dy) + 4:      # masih bergerak, atau sudah di ujung daftar
            b = self._diam()
            if b is None:
                return None, None
            s = self._tergeser(a, b)
        return b, s

    def _halaman_berikut(self, a):
        """Gulung sampai barang yang tadi terpotong di bawah jadi yang paling atas. None: sudah mentok."""
        kotak = self._kotak(a)
        batas = next((y0 for y0, y1 in kotak if y1 > 934), None)
        ujung, self.ujung = self.ujung, False
        if batas is None:                   # tepat di sela dua barang: yang berikutnya mulai di bawah barang terakhir
            batas = kotak[-1][1] + 20 if kotak else 850
        jauh = max(60, min(SEKALI_HARGA, batas - 250))
        for dy in (180,) if ujung else (jauh, 180):     # yang tadi sudah tertahan di ujung: cukup dipastikan sekali
            b, s = self._gulung(a, dy)
            if b is None:
                return None
            if s is None or s > 3:
                self.pernah = True
                self.ujung = s is not None and s < dy - 30
                break
        else:
            if self.m.belanja.kilat and not self.pernah:
                self.m.belanja.cara_biasa()             # sentuhan langsungnya tidak sampai, bukan daftarnya yang habis
                return self._halaman_berikut(a)
            return None
        self.kabur += s is None             # tidak jelas tergulung berapa: nanti diperiksa sekali lagi dari atas
        if s is not None and batas - s < 216:           # kelewatan: barangnya terpotong lagi di atas
            b, _ = self._gulung(b, batas - s - 246)
        return b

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
            m.belanja._siapkan_jari()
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
        """Sekali jalan dari atas ke bawah. Kalau ada yang tidak terbaca atau jumlahnya kurang, sekali lagi."""
        m, jadi, self.pernah = self.m, [], False
        for kali in range(2):
            a = m._frame() if kali else self._diam()
            a = self._ke_atas(a) if a is not None and self._di_harga(a) else None
            self.kabur, self.ujung = 0, False
            for _ in range(25):
                if a is None or not m.jalan or m.jam.time() > batas:
                    break
                j, buram = self._samakan(a)
                jadi += j
                self.kabur += buram
                if len(jadi) >= jumlah and not self.kabur:
                    return self._lapor(jadi)
                a = self._halaman_berikut(self.akhir)
            if not self.kabur:
                break
        return self._lapor(jadi)

    def _lapor(self, jadi):
        if jadi:
            self.m.catat("harga disamakan: " + ", ".join(f"Rp{x} jadi Rp{y}" for x, y in jadi))
        return len(jadi)
