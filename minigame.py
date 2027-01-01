"""Popup warga, Hitung Kembalian Kilat, Bungkus Rapi, dan Adu Warung."""
from functools import lru_cache

import numpy as np

from baca import kotak, mirip, potongan, ubah_ukuran
from layar import abu, cari_teks


def potong(a, x0, y0, x1, y1):
    """Potongan layar; koordinat dalam skala 2000x900."""
    return a[round(y0 * 1.2):round(y1 * 1.2), round(x0 * 1.2):round(x1 * 1.2)].astype(np.int16)


gelap = lambda a: a.max(2) < 125
kuning = lambda a: (a[..., 0] > 190) & (a[..., 1] > 150) & (a[..., 2] < 150)
putih = lambda a: a.min(2) > 175


class Popup:
    nama = "popup"

    def __init__(self, mesin):
        self.m = mesin
        self.pilih = {"Pesanan borongan": "borongan", "Kasih utang": "utang", "Main!": "minigame", "Saya akan lawan!": "lawan_preman", "Tagih penuh": "tagih_penuh", "Oke, aku cek": "harga", "Lanjut": None, "Buka Warung": "buka_warung", "Mantap!": None,
                      "Serahkan pesanan": None}
        self.dana_coba, self.dana_kapan = 0, -1e9
        self.tagih_coba, self.tagih_kapan, self.tagih_lapor = 0, -1e9, False

    @staticmethod
    def cicil(a, x, y):
        """Titik tengah tombol biru CICIL 0% di sebelah kanan tombol kuning (x, y), atau None."""
        r = a[y - 30:y + 31, x:x + 900].astype(np.int16)
        biru = (r[..., 2] > 180) & (r[..., 2] - r[..., 0] > 90) & (r[..., 1] > 90) & (r[..., 1] < 190)
        kolom = np.where(biru.mean(0) > 0.45)[0]        # tulisan dan logo DANA putih, jadi tidak perlu penuh
        for g in np.split(kolom, np.where(np.diff(kolom) > 60)[0] + 1):
            if len(g) and 200 <= g[-1] - g[0] <= 480:
                return x + int(g[0] + g[-1]) // 2, y
        return None

    def _tiga_tombol(self, a):
        """Popup utang yang tulisannya tidak terbaca: kuning, kuning, biru, sejajar dan sama lebar."""
        k = [q for q in self.m.bawaan.kotak_kuning(a) if q[2] - q[0] > 200]
        for p in k:
            for q in k:
                if 0 < q[0] - p[2] < 80 and abs(p[1] - q[1]) < 13 and abs((p[2] - p[0]) - (q[2] - q[0])) < 25:
                    x, y = (q[0] + q[2]) // 2, (q[1] + q[3]) // 2
                    if 31 < y < a.shape[0] - 31 and self.cicil(a, x, y):
                        return "Kasih utang", (x, y)
        return None

    def utang(self, a, x, y):
        """DANA CICIL kalau tombolnya ada: uangnya langsung diterima. Kalau tidak, dicatat di buku utang."""
        m = self.m
        if m.jam.time() - self.dana_kapan > 12:
            self.dana_coba = 0
        p = self.cicil(a, x, y) if m.cfg["utang_dana"] else None
        if p is None or self.dana_coba >= 2:
            m.catat("popup: kasih utang, dicatat di buku")
            m.hp.ketuk(x, y)
        else:
            self.dana_coba, self.dana_kapan = self.dana_coba + 1, m.jam.time()
            m.catat("popup: CICIL 0% lewat DANA")
            m.hp.ketuk(*p)
        m.jam.sleep(0.7)

    def tagihan(self, a):
        """Titik tengah tombol kuning "Bayar Rp..." yang bersebelahan dengan tombol gelap ("Tidak ada uang"), atau None.

        Dipakai debt collector motor, dan tagihan lain yang bentuknya sama. Tombol sebelahnya wajib ada supaya
        halaman bayar belanjaan tidak ikut terjawab.
        """
        t = self.m.bawaan.judul_["bayar rp"][2]
        for x0, y0, x1, y1 in self.m.bawaan.kotak_kuning(a):
            if not (220 < x1 - x0 < 620 and 60 < y1 - y0 < 140):
                continue
            y = (y0 + y1) // 2
            for s in (a[y0 + 14:y1 - 14, x1 + 50:x1 + 220], a[y0 + 14:y1 - 14, max(0, x0 - 220):max(0, x0 - 50)]):
                beda = np.abs(s.astype(np.int16) - (42, 56, 77)).max(2) < 14
                if beda.size and beda.mean() > 0.4:
                    break
            else:
                continue
            # Nominalnya beda-beda panjang, jadi "Bayar Rp" dicari di separuh kiri tombol.
            if cari_teks(abu(a[y - 30:y + 30, x0:min(x1, x0 + t.shape[1] + 110)]), t) > 0.75:
                return (x0 + x1) // 2, y
        return None

    def bayar(self, x, y):
        """Langsung dibayar. Dua kali ditekan masih ada (uang kurang): pemain yang memutuskan, motornya taruhannya."""
        m, kini = self.m, self.m.jam.time()
        if kini - self.tagih_kapan > 30:
            self.tagih_coba, self.tagih_lapor = 0, False
        self.tagih_kapan = kini
        if self.tagih_coba >= 2:
            m.status = "tagihan belum bisa dibayar, kamu yang pilih"
            if not self.tagih_lapor:
                self.tagih_lapor = True
                m.catat("tagihan sudah ditekan bayar dua kali tapi belum hilang, mungkin uangnya kurang. Pilih sendiri di HP", True)
            m.jam.sleep(0.5)
            return
        self.tagih_coba += 1
        m.catat("ada tagihan, dibayar sekarang", True)
        m.hp.ketuk(x, y)
        m.jam.sleep(1.5)
        b = m._frame()
        ya = m.bawaan.tombol(b, ["Ya, bayar"]) if b is not None else None
        if ya:
            m.hp.ketuk(*ya["Ya, bayar"])
            m.jam.sleep(0.7)

    def kenal(self, a):
        p = self.tagihan(a)
        if p:
            self.diam, self.biarkan = not self.m.cfg["bayar_sewa"], False
            self.hasil = ("tagihan", p)
            return True
        t = self.m.bawaan.tombol(a, list(self.pilih))
        if self.m.bawaan.ada_judul(a, "pesanan borongan"):
            # Dua tombolnya sama-sama kuning: Tolak halus di kiri, Terima di kanan.
            k = [q for q in self.m.bawaan.kotak_kuning(a) if q[2] - q[0] > 250 and q[1] > 550]
            t = {"Pesanan borongan": ((k[-1][0] + k[-1][2]) // 2, (k[-1][1] + k[-1][3]) // 2)} \
                if len(k := sorted(k)) == 2 and k[0][2] < 1210 < k[1][2] else {}
        self.hasil = next((x for x in t.items() if self.pilih[x[0]] is None or self.m.cfg[self.pilih[x[0]]]), None)
        if not self.hasil and self.m.cfg["utang"] and self.m.cfg["utang_dana"]:
            self.hasil = self._tiga_tombol(a)
        if self.hasil and self.hasil[0] == "Buka Warung" and \
                (self.m.harian.sudah_tutup(a) or self.m.jam.time() < self.m.belanja.tunda_buka):
            self.hasil = None
        # Popup yang saklarnya dimatikan: dikenal, tapi dibiarkan untuk pemain.
        self.diam = self.hasil is None and any(self.pilih[n] not in (None, "buka_warung") for n in t)
        self.biarkan = bool(self.hasil) and self.hasil[0] == "Lanjut" and self.hasil_mancing(a)
        return self.diam or self.hasil is not None

    def menunggu(self, a):
        """Popup yang harus dijawab sudah di depan: urusan lain (belanja, harga, buku) dihentikan dulu."""
        return bool(self.m.bawaan.tombol(a, ["Main!", "Kasih utang", "Tagih penuh", "Saya akan lawan!", "Oke, aku cek"])) \
            or self.m.bawaan.ada_judul(a, "pesanan borongan") or self.tagihan(a) is not None

    def hasil_mancing(self, a):
        """Kartu hasil mancing: jangan dilanjutkan sendiri, pemain bisa memilih kali 2 lewat iklan."""
        n = self.m.tampilan.nama(a, redup=True)
        if n:
            return n in ("mancing", "kebun")
        # Kerja sampingan yang judulnya terbaca sudah kembali di atas. Tanpa judul: lihat dari mana asalnya.
        return self.m.konteks in ("mancing", "luar")

    def kerja(self, a):
        if self.diam:
            self.m.status = "popup ini dimatikan di panel, kamu yang pilih"
            self.m.jam.sleep(0.4)
            return
        nama, (x, y) = self.hasil
        if nama == "tagihan":
            return self.bayar(x, y)
        if self.biarkan:
            self.m.status = "hasil mancing: Lanjut atau kali 2, kamu yang pilih"
            self.m.jam.sleep(0.4)
            return
        if nama == "Kasih utang":
            self.m.jam.sleep(0.3)           # popupnya bisa masih bergerak masuk
            b = self.m._frame()
            if b is None or not self.kenal(b) or self.diam or self.hasil[0] != nama:
                return
            return self.utang(b, *self.hasil[1])
        self.m.catat("popup: " + nama)
        self.m.hp.ketuk(x, y)
        self.m.jam.sleep(0.7)
        if nama == "Oke, aku cek":
            self.m.harga.kerja()


def pecahan(sisa, laci):
    """Lembar paling sedikit untuk `sisa` dengan isi laci terbatas. [nilai, ...] atau None."""
    jenis = sorted((n for n, j in laci.items() if j > 0), reverse=True)

    @lru_cache(None)
    def cari(i, s):
        if s == 0:
            return ()
        if i == len(jenis):
            return None
        n, terbaik = jenis[i], None
        for j in range(min(laci[n], s // n), -1, -1):
            r = cari(i + 1, s - n * j)
            if r is not None and (terbaik is None or j + len(r) < len(terbaik)):
                terbaik = (n,) * j + r
        return terbaik
    r = cari(0, sisa)
    return None if r is None else list(r)


class Kembalian:
    nama = "kembalian"

    def __init__(self, mesin):
        self.m, self.buntu = mesin, -1e9
        self.slot, self.terlihat = {}, -1e9     # nilai uang tiap kotak laci selama satu permainan

    def kenal(self, a):
        return self.m.bawaan.ada_judul(a, "kembalian")

    def struk(self, a):
        """Jumlah kembalian, diperiksa silang dengan DIBAYAR - TOTAL."""
        b = self.m.bawaan
        tegak = lambda r: np.stack([np.roll(r[:, x], round(x * 0.0225), 0) for x in range(r.shape[1])], 1)
        k = b.rupiah(tegak(gelap(potong(a, 440, 728, 735, 782))))
        r = potong(a, 560, 615, 772, 715)
        merah = (r[..., 0] > 140) & (r[..., 1] < 135) & (r[..., 2] < 130)
        hijau = (r[..., 1] > r[..., 0] + 25) & (r[..., 0] < 150)
        total, bayar = b.rupiah(tegak(merah)), b.rupiah(tegak(hijau))
        selisih = bayar - total if total is not None and bayar is not None else None
        if k is not None and selisih is not None and k != selisih:
            return None
        return k if k is not None else selisih

    def isi(self, a):
        return self.m.bawaan.rupiah(kuning(potong(a, 1400, 594, 1607, 640)))

    def laci(self, a):
        """{nilai: (jumlah, x, y)}"""
        b, hasil = self.m.bawaan, {}
        m = kuning(potong(a, 830, 368, 1625, 396))
        x = np.where(m.any(0))[0]
        if not len(x):
            return hasil
        for g in np.split(x, np.where(np.diff(x) > 40)[0] + 1):
            n = b.angka(m[:, g[0]:g[-1] + 1]).lstrip("?")
            c = 830 + (g[0] + g[-1]) / 2.4
            if not n.isdigit():
                continue
            kotak_ke = self.slot.setdefault(round((c - 933) / 193), {})
            for naik in (0, 7, 14, 21):             # makin tebal tumpukannya, makin tinggi lembar teratas
                nilai = b.angka(putih(potong(a, c - 57, 434 - naik, c + 27, 478 - naik)))
                if nilai in ("500", "1000", "2000", "5000", "10000", "20000", "50000", "100000"):
                    kotak_ke[int(nilai)] = kotak_ke.get(int(nilai), 0) + 1
                    break
            # Uang yang sedang melayang bisa menutupi angkanya; isi tiap kotak tidak pernah berubah.
            if kotak_ke:
                hasil[max(kotak_ke, key=kotak_ke.get)] = (int(n), round((c - 55) * 1.2), round(455 * 1.2))
        return hasil

    def kerja(self, a):
        m = self.m
        m.status = "minigame kembalian"
        if m.jam.time() - self.terlihat > 8:
            self.slot = {}
        self.terlihat = m.jam.time()
        butuh, isi, laci = self.struk(a), self.isi(a), self.laci(a)
        if butuh is None or isi is None or not laci:
            m.jam.sleep(0.04)
            return
        if isi == butuh:
            m.jam.sleep(0.04)                       # game lanjut sendiri ke struk berikutnya
            return
        rencana = pecahan(butuh - isi, {n: j for n, (j, _, _) in laci.items()}) if isi < butuh else None
        if rencana is None:
            if m.jam.time() - self.buntu > 1.5:     # bisa jadi cuma tertutup uang yang sedang melayang
                self.buntu = m.jam.time()
            if m.jam.time() - self.buntu < 0.4:
                m.jam.sleep(0.12)
            elif isi:
                m.hp.ketuk(1822, 912)               # Kosongkan
                m.jam.sleep(0.4)
            else:
                m.jam.sleep(0.5)
            return
        # Semua lembarnya sekaligus. Struk berikutnya langsung muncul begitu jumlahnya pas.
        kertas = lambda b: potong(b, 440, 300, 735, 782)[::6, ::6]
        lama = kertas(a)
        m.hp.ketuk_banyak([laci[n][1:] for n in rencana], 0.06)
        batas = m.jam.time() + 0.6
        while m.jam.time() < batas:
            b = m._frame()
            if b is None or not self.kenal(b) or np.abs(kertas(b) - lama).mean() > 6:
                return
            kini = self.isi(b)
            if kini is not None and kini != isi:
                isi, batas = kini, m.jam.time() + 0.6   # masih ada lembar yang menyusul
            m.jam.sleep(0.02)


class Bungkus:
    nama = "bungkus"
    BARANG = ((488, 430), (712, 430), (488, 656), (712, 656))
    LUBANG_X, BARIS_Y = (1212, 1343, 1475), (417, 563, 710)      # atas, tengah, bawah

    def __init__(self, mesin):
        self.m = mesin

    def kenal(self, a):
        return self.m.bawaan.ada_judul(a, "bungkus")

    def baca(self, a):
        """([jenis tiap slot], [[terisi] tiap baris]); jenis 0/1/2 = atas/tengah/bawah, None = kosong."""
        jenis = []
        for x, y in self.BARANG:
            r = potong(a, x - 45, y - 40, x + 45, y + 40)
            if r.mean(2).std() < 14:
                jenis.append(None)
                continue
            t = potong(a, x - 62, y + 55, x + 62, y + 74)
            pink = ((t[..., 0] > 195) & (t[..., 2] > 125) & (t[..., 0] > t[..., 2] + 25)).sum()
            biru = ((t[..., 2] > 170) & (t[..., 2] > t[..., 0] + 15)).sum()
            jenis.append(0 if pink > 150 else 2 if biru > 90 else 1)
        terisi = [[bool(potong(a, x - 25, y - 25, x + 25, y + 25).mean(2).std() > 9) for x in self.LUBANG_X]
                  for y in self.BARIS_Y]
        return jenis, terisi

    def kerja(self, a):
        m = self.m
        m.status = "minigame bungkus rapi"
        jenis, terisi = self.baca(a)
        gerak = 0
        for (x, y), j in zip(self.BARANG, jenis):
            if j is None or all(terisi[j]) or not m.jalan:
                continue
            i = terisi[j].index(False)
            terisi[j][i] = True
            m.hp.seret(x * 1.2, y * 1.2, self.LUBANG_X[i] * 1.2, self.BARIS_Y[j] * 1.2, m.cfg["seret_ms"])
            gerak += 1
        m.jam.sleep(0.25 if gerak else 0.1)


class Adu:
    nama = "adu"
    KOLOM = (328, 523, 1467, 1664)
    BARIS = (324, 456, 589, 721, 853)       # tulisan nama di rak

    def __init__(self, mesin):
        self.m = mesin
        self.buntu = None                   # sejak kapan ada barang yang tidak ketemu di rak

    def kenal(self, a):
        # Tenda merah di kiri, tenda biru di kanan, dan tombol jeda biru di pojok.
        w = lambda x, y, c: np.abs(a[y - 3:y + 4, x - 3:x + 4].astype(int).mean((0, 1)) - c).sum() < 75
        merah, putih, biru = (254, 107, 118), (230, 238, 242), (81, 193, 255)
        return bool(w(285, 210, merah) and w(350, 225, putih) and w(414, 210, merah) and
                    w(1656, 210, biru) and w(1718, 225, putih) and w(2085, 93, biru))

    def latihan(self, a):
        return int(kuning(potong(a, 840, 187, 1160, 204)).sum()) > 900

    KARTU = np.array((231, 235, 250))       # warna kertas pesanan

    def kartu(self, a):
        """(kiri, kanan, bawah) kertas pesanan. Lebarnya ikut nama barang, jadi dicari, bukan dihafal."""
        sama = lambda r: np.abs(r.astype(np.int16) - self.KARTU).max(-1) < 16
        kolom = sama(a[602:608, 600:1500]).mean(0) > 0.6
        if not kolom[412]:
            return None
        putus = np.flatnonzero(~kolom)
        x0 = 600 + int(max(putus[putus < 412], default=-1)) + 1
        x1 = 600 + int(min(putus[putus > 412], default=900))
        baris = np.flatnonzero(~sama(a[608:1000, x0 + 10:x0 + 22]).all(1))
        return (x0, x1, 608 + int(baris[0]) if len(baris) else 1000) if x1 - x0 > 300 else None

    def _jumlah(self, k):
        """Potongan tulisan satu baris -> (potongan nama, (ada, minta)). Angkanya selalu paling kanan."""
        b = self.m.bawaan
        huruf = [p for p in k if p[2].shape[0] >= 14 and p[2].sum() >= 20]
        baca = [b.angka(p[2]) for p in huruf]
        for i in range(len(huruf) - 2, 0, -1):
            if baca[i] == "/":
                ada, minta = baca[i - 1], "".join(baca[i + 1:i + 3])
                if ada.isdigit() and minta.isdigit() and int(minta):
                    return huruf[i - 1][0], (int(ada), int(minta))
        return None, None

    def pesanan(self, a):
        """[{y, nama, ikon, jumlah}]"""
        k = self.kartu(a)
        if k is None:
            return []
        kiri, kanan, bawah = k
        x0 = kiri + 80                      # tulisan nama mulai di sini, ikonnya di kiri
        tinta = gelap(a[608:bawah, x0:kanan - 30].astype(np.int16))
        # Jumlah rata kanan. Satu gugus tinggi = satu barang, walaupun namanya sampai dua baris.
        ada = np.flatnonzero(tinta[:, kanan - 102 - x0:kanan - 60 - x0].sum(1) > 1)
        gugus = [g for g in np.split(ada, np.flatnonzero(np.diff(ada) > 6) + 1) if 14 <= len(g) <= 34]
        tengah = [int(g[0] + g[-1]) // 2 for g in gugus]
        hasil = []
        for i, c in enumerate(tengah):
            y0 = (tengah[i - 1] + c) // 2 if i else 0
            y1 = (tengah[i + 1] + c) // 2 if i + 1 < len(tengah) else min(len(tinta), c + (c - y0 if i else 40))
            baris = tinta[max(0, c - 22):c + 22]
            x, jumlah = self._jumlah(potongan(baris))
            nama = tinta[y0:y1, :max(1, x - 2 if x else kanan - 122 - x0)]
            y = 608 + c
            hasil.append({"y": y, "nama": kotak(nama), "ikon": a[y - 25:y + 25, kiri + 27:kiri + 73].astype(np.int16), "jumlah": jumlah})
        return hasil

    @staticmethod
    def _ikon(r, latar):
        """Rapikan ikon ke 20x20 warna, latar dibuang."""
        m = np.abs(r - latar).sum(2) > 45
        ys, xs = np.where(m.sum(1) > 1)[0], np.where(m.sum(0) > 1)[0]
        if len(ys) < 8 or len(xs) < 8:
            return None
        r = np.where(m[..., None], r, 128)[ys[0]:ys[-1] + 1, xs[0]:xs[-1] + 1]
        return np.stack([ubah_ukuran(r[..., c], 20, 20) for c in range(3)]), len(xs) / len(ys)

    def cari(self, a, baris, nekat=False):
        """Titik ketuk barang: gabungan kecocokan tulisan dan gambar."""
        n, k = baris["nama"], self._ikon(baris["ikon"], self.KARTU)
        if n is None:
            return None
        dua = n.shape[0] > 40               # nama dua baris: hurufnya tidak sejajar dengan di rak, pakai gambarnya
        nilai = []
        for y in self.BARIS:
            for x in self.KOLOM:
                l = kotak(potong(a, x - 85, y - 11, x + 85, y + 13).min(2) > 175)
                if l is None:
                    continue
                s = 0
                if not dua:
                    w = max(6, round(24 * n.shape[1] / n.shape[0]))
                    beda = abs(np.log(n.shape[1] * l.shape[0] / n.shape[0] / l.shape[1]))
                    s = max(0, mirip(ubah_ukuran(n, 24, w), ubah_ukuran(l, 24, w))) - beda
                    if n.shape[1] < l.shape[1]:     # namanya terpotong angka: hurufnya sama besar, bandingkan awalnya
                        p = kotak(l[:, :n.shape[1]])
                        if n.shape[1] > 90 and abs(p.shape[0] - n.shape[0]) < 6:
                            s = max(s, mirip(ubah_ukuran(n, 24, w), ubah_ukuran(p, 24, w)) - 0.1)
                g = self._ikon(potong(a, x - 78, y - 90, x - 6, y - 15), a[round((y - 24) * 1.2), round((x + 30) * 1.2)].astype(np.int16))
                i = mirip(k[0], g[0]) - abs(np.log(k[1] / g[1])) if k and g else 0
                nilai.append((s + i, x, y))
        nilai.sort(reverse=True)
        if len(nilai) < 2:
            return None
        # Sudah lama tidak ketemu: ambil yang paling mirip daripada pembelinya pergi.
        if not nekat and (nilai[0][0] < (0.6 if dua else 0.9) or nilai[0][0] - nilai[1][0] < (0.15 if dua else 0.25)):
            return None
        if nilai[0][0] < 0.45:
            return None
        return nilai[0][1] * 1.2, (nilai[0][2] - 42) * 1.2

    def kerja(self, a):
        m = self.m
        if self.latihan(a) or not m.cfg["adu_peringkat"]:
            m.status = "adu warung: kamu yang main"
            m.jam.sleep(1)
            return
        m.status = "adu warung peringkat"
        jeda = m.cfg["adu_jeda"]
        p = self.pesanan(a)
        ketuk, sulit = 0, False
        for b in p:
            if not b["jumlah"] or b["jumlah"][0] >= b["jumlah"][1]:
                continue
            t = self.cari(a, b, self.buntu is not None and m.jam.time() - self.buntu > 1.2)
            if t is None:
                sulit = True
                continue
            for _ in range(b["jumlah"][1] - b["jumlah"][0]):
                m.hp.ketuk(*t)
                m.jam.sleep(jeda)
                ketuk += 1
            if jeda > 0.2:
                break                       # satu barang, lalu baca ulang: pesanannya bisa sudah ganti
        self.buntu = (self.buntu or m.jam.time()) if sulit and not ketuk else None
        # Beri waktu angka naik supaya barang tidak kelebihan.
        m.jam.sleep(0.45 if ketuk else 0.1)


class Qris:
    """Cek QRIS: seret HP pembeli ke kode QR, lalu terima atau tolak bukti bayarnya."""
    nama = "qris"
    QR = (632, 640)
    TERIMA, TOLAK = (1500, 938), (2004, 938)

    def __init__(self, mesin):
        self.m = mesin
        self.tolak = None                   # alasan menolak di gambar sebelumnya
        self.sebab = ""
        self.geser, self.gagal, self.kilat = False, 0, False     # HP pembeli barusan digeser; berapa kali tidak mempan
        self.ragu = self.sudah = None       # sejak kapan struknya tidak yakin; kapan terakhir dijawab

    def kenal(self, a):
        return self.m.bawaan.ada_judul(a, "cek qris")

    @staticmethod
    def struk(a):
        """(x kiri, x kanan, y bawah kepala, "berhasil"/"gagal") layar bukti bayar, atau None kalau belum diam."""
        r = a[240:540:4, 660:1260:4].astype(np.int16)
        hijau = (np.abs(r - (32, 128, 77)).max(2) < 28)
        merah = (np.abs(r - (217, 63, 48)).max(2) < 34)
        for m, nama in ((hijau, "berhasil"), (merah, "gagal")):
            x, y = np.flatnonzero(m.sum(0) > 25), np.flatnonzero(m.mean(1) > 0.3)
            if len(x) and len(y) and 398 <= 4 * (x[-1] - x[0] + 1) <= 425:
                return 660 + 4 * int(x[0]), 664 + 4 * int(x[-1]), 244 + 4 * int(y[-1]), nama
        return None

    @staticmethod
    def sama_persis(a, b, batas, sisa):
        """Dua potongan gambar bertulisan sama? Ukurannya boleh beda, hurufnya tidak.

        a, b: tebal tinta 0..1. Dibandingkan per potongan selebar satu huruf: kemiripan terendahnya harus di atas
        `batas`, dan bercak yang beda (palang di G yang tidak ada di C atau O) harus lebih tipis dari `sisa`.
        """
        rapat = []
        for t in (a, b):
            k = t > 0.45
            y, x = np.flatnonzero(k.sum(1) > 2), np.flatnonzero(k.sum(0) > 1)
            if len(y) < 10 or len(x) < 20:
                return False
            rapat.append(t[y[0]:y[-1] + 1, x[0]:x[-1] + 1])
        a, b = rapat
        if abs(np.log(a.shape[1] * b.shape[0] / a.shape[0] / b.shape[1])) > 0.14:
            return False
        w = round(a.shape[1] / a.shape[0] * 28)
        a, b = ubah_ukuran(a, 28, w), np.pad(ubah_ukuran(b, 28, w), ((2, 2), (4, 4)))
        # Semua geseran (5 x 9) dihitung sekaligus; hasilnya sama dengan mirip() satu per satu.
        jendela = np.lib.stride_tricks.sliding_window_view(b, (28, 18))
        for x in range(0, w - 17, 6):
            p, c = a[:, x:x + 18], jendela[:5, x:x + 9]
            p0, c0 = (p - p.mean()).ravel(), c.reshape(45, -1)
            ragam = np.einsum("ij,ij->i", c0, c0) - c0.mean(1) ** 2 * c0.shape[1]
            semua = (c0 @ p0 / (np.sqrt((p0 @ p0) * np.maximum(ragam, 0)) + 1e-6)).reshape(5, 9)
            dy, dx = np.unravel_index(int(semua.argmax()), semua.shape)
            if semua[dy, dx] < batas:
                return False
            i = np.pad(np.pad(p - c[dy, dx], 3), ((1, 0), (1, 0))).cumsum(0).cumsum(1)
            if np.abs(i[7:, 7:] - i[:-7, 7:] - i[7:, :-7] + i[:-7, :-7]).max() / 49 > sisa:
                return False
        return True

    def periksa(self, a, s):
        """True terima, False tolak (alasannya di self.sebab), None kalau ada yang belum terbaca."""
        x0, x1, y, hasil = s
        if hasil == "gagal":
            self.sebab = "pembayaran gagal"
            return False
        b = self.m.bawaan
        total = a[215:340, 1760:2210].astype(np.int16)
        bayar = a[y + 28:y + 132, x0 + 14:x1 - 14].astype(np.int16)
        harga = b.rupiah((total[..., 0] - total[..., 1] > 70) & (total[..., 1] < 120))
        dibayar = b.rupiah(bayar.max(2) < 120)
        self.sebab = f"nominal Rp{dibayar}, harusnya Rp{harga}"
        if harga is None or dibayar is None:
            return None
        if harga != dibayar:
            return False
        self.sebab = "tulisan nominalnya beda"
        tinta = lambda r, k: np.clip((np.percentile(r[..., k], 90) - r[..., k].astype(np.float32)) / 195, 0, 1)
        # Angka yang salah baca dua-duanya bisa kebetulan sama, jadi gambarnya dicocokkan juga. Asli: beda 0.22 ke bawah.
        if not self.sama_persis(tinta(a[215:340, 1760:2210], 1), tinta(a[y + 28:y + 132, x0 + 14:x1 - 14], 1), 0.8, 0.3):
            return False
        self.sebab = "nama tujuan bukan warung kita"
        # Nama palsu bisa cuma beda satu huruf (UCENG jadi UCANG). Yang asli nilainya 0.95 ke atas, palsu 0.88 ke bawah.
        if not self.sama_persis(tinta(a[296:334, 1400:1760], 0), tinta(a[y + 222:y + 276, x0 + 14:x1 - 14], 0), 0.915, 0.21):
            return False
        # Struk palsu lain: tulisannya salah ketik ("Berhasll"), atau bulatannya kosong tanpa centang.
        self.sebab = "tulisan Pembayaran Berhasil-nya beda"
        kepala = a[y - 66:y - 6, x0 + 10:x1 - 10, 0].astype(np.float32)
        kepala = np.clip((kepala - np.percentile(kepala, 20)) / 195, 0, 1)
        if not self.sama_persis(kepala, b.judul_["qris judul"][2] / 255, 0.93, 0.18):
            return False
        self.sebab = "tidak ada tanda centang"
        c = (x0 + x1) // 2
        bulat = a[y - 200:y - 120, c - 34:c + 34].astype(np.int16)
        if (bulat[..., 1] - bulat[..., 0] > 50).mean() < 0.12:
            return False
        self.sebab = "bukan bukti hari ini"
        # Bukti hari ini selalu ditutup "WIB"; yang lama bertulisan "Kemarin 10.02".
        kaki = abu(a[y + 350:y + 420, x0:x1])
        wib, lama = (cari_teks(kaki, b.judul_[n][2]) for n in ("qris wib", "qris kemarin"))
        return wib > 0.75 and lama < 0.7

    def kerja(self, a):
        m = self.m
        m.status = "cek QRIS"
        self.kilat = self.gagal < 2 and m.hp.siap_jari() != "input"
        aksi = -1e9                             # kapan terakhir menyentuh: gambar sebelum itu sudah basi
        try:
            while m.jalan and a is not None and self.kenal(a) and not m._dimatikan(self, a):
                if m.hp.saat_gambar > aksi + 0.03 and self._urus(a):
                    aksi = m.jam.time()
                a = m._frame(kembar=True)
        finally:
            m.hp.layar_selesai()

    def _urus(self, a):
        """Satu gambar. True kalau layarnya disentuh."""
        m, kini = self.m, self.m.jam.time()
        s = self.struk(a)
        if s:
            self.geser = False
            if self.sudah is not None and kini - self.sudah < 0.7:
                return False                    # jawabannya sedang diproses, struk yang sama masih terlihat
            sah = self.periksa(a, s)
            if sah is None:
                self.ragu = self.ragu or kini
                if kini - self.ragu < 1.5:
                    return False
                m.catat("struk QRIS tidak terbaca jelas, ditolak")
            elif sah is False and s[3] != "gagal":
                # Yang sah harus lolos semua pemeriksaan, jadi sekali cukup. Yang ditolak bisa karena gambarnya
                # masih bergerak: harus dua gambar berturut-turut dengan alasan yang sama.
                if self.tolak != self.sebab:
                    self.tolak = self.sebab
                    return False
            if sah is False:
                m.catat("struk QRIS ditolak: " + self.sebab)
            self.tolak = self.ragu = None
            self.sudah = kini
            self._ketuk(*(self.TERIMA if sah else self.TOLAK))
            return True
        self.ragu = self.tolak = None
        # HP pembeli: bidang gelap di kanan kode QR.
        r = a[380:1000:6, 1050:2200:6]
        gelap_ = r.max(2) < 75
        x, y = np.flatnonzero(gelap_.sum(0) > 35), np.flatnonzero(gelap_.sum(1) > 25)
        if 38 <= len(x) <= 75 and len(y) > 50:
            self.sudah = None
            self._seret(1050 + 3 * int(x[0] + x[-1]), 380 + 3 * int(y[0] + y[-1]))
            return True
        return False

    def _ketuk(self, x, y):
        hp = self.m.hp
        if not self.kilat:
            hp.ketuk(x, y)
            return
        hp.jari_turun(0, *hp._t(x, y))
        self.m.jam.sleep(0.05)
        hp.jari_naik(0)

    def _seret(self, x, y):
        """HP pembeli ke kode QR. Kalau HP-nya masih di tempat sesudah digeser langsung, berarti caranya tidak mempan."""
        hp, jam = self.m.hp, self.m.jam
        self.gagal += self.geser and self.kilat
        self.kilat &= self.gagal < 2
        self.geser = True
        if not self.kilat:
            hp.seret(x, y, *self.QR, 250)
            return
        (x, y), (x2, y2) = hp._t(x, y), hp._t(*self.QR)
        hp.jari_turun(0, x, y)
        try:
            jam.sleep(0.04)
            for k in (0.1, 0.35, 0.65, 0.9, 1, 1):
                hp.jari_geser(0, x + (x2 - x) * k, y + (y2 - y) * k)
                jam.sleep(0.016)
        finally:
            hp.jari_naik(0)
