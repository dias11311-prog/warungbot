"""Menagih utang yang lewat janji: Buku Hutang > cap merah "Tagih!" > chat warganya > Tagih halus.

Sekali tiap hari di game, waktu warung sepi. Koordinat piksel layar 2400x1080.
"""
import numpy as np

from layar import abu, cari_teks

IKON_X, TUTUP, TUTUP_HP = 2190, (1200, 894), (1370, 997)
DAFTAR = (396, 834)                         # bagian buku yang bisa digulung


class Tagih:
    LAMA = 45                               # paling lama sekali buka; sisanya di sepi berikutnya

    def __init__(self, mesin):
        self.m = mesin
        self.lagi, self.gagal = 0.0, 0
        self.hari = None                    # gambar tanggal yang terakhir selesai ditagih
        self.halaman = self.lewat = 0       # sampai mana hari ini

    # ---------- baca layar ----------
    def ikon(self, a):
        """Titik ikon BUKU HUTANG kalau ada angka merahnya (masih ada yang belum bayar), atau None."""
        t = self.m.bawaan.judul_["buku hutang ikon"][2]
        for y in (1007, 988):               # dua tinggi menu yang dikenal
            area = abu(a[y - t.shape[0] // 2 - 5:y + t.shape[0] // 2 + 6, IKON_X - t.shape[1] // 2 - 6:IKON_X + t.shape[1] // 2 + 7])
            if area.max() > 190 and cari_teks(area, t) > 0.75:
                r = a[y - 106:y - 102, IKON_X + 43:IKON_X + 50].astype(np.int16)
                merah = (r[..., 0] > 200) & (r[..., 1] < 140) & (r[..., 2] < 140)
                return (IKON_X, y - 60) if merah.mean() > 0.6 else None
        return None

    @staticmethod
    def tanggal(a):
        """Tulisan "KAMIS, 27 FEB" sebagai gambar hitam putih."""
        return a[126:157, 106:290].min(2) > 185

    def _hari_sama(self, a):
        if self.hari is None:
            return False
        t = self.tanggal(a)
        return (t & self.hari).sum() > 0.9 * max(t.sum(), self.hari.sum(), 1)

    def di_buku(self, a):
        return self.m.bawaan.ada_judul(a, "buku hutang")

    def di_hp(self, a):
        return self.m.bawaan.ada_judul(a, "tutup hp")

    @staticmethod
    def cap(a):
        """Titik tengah semua cap merah "Tagih!" yang terlihat utuh, dari atas."""
        r = a[DAFTAR[0]:DAFTAR[1], 1530:1680].astype(np.int16)
        merah = (r[..., 0] > 150) & (r[..., 1] < 120) & (r[..., 2] < 120)
        baris = merah.sum(1) > 1
        tepi = np.flatnonzero(np.diff(np.concatenate(([0], baris.astype(np.int8), [0]))))
        hasil = []
        for y0, y1 in zip(tepi[::2], tepi[1::2]):
            x = np.flatnonzero(merah[y0:y1].any(0))
            if 48 <= y1 - y0 <= 80 and np.ptp(x) > 85:
                hasil.append((1530 + int(x[0] + x[-1]) // 2, DAFTAR[0] + int(y0 + y1) // 2))
        return hasil

    @staticmethod
    def masih_ada(a):
        """Baris paling bawah belum hijau (lunas): di bawahnya mungkin masih ada yang menunggak."""
        r = a[755:828, 760:960].astype(np.int16)
        tinta = r.max(2) - r.min(2) > 60
        hijau = tinta & (r[..., 1] > r[..., 0]) & (r[..., 1] > r[..., 2])
        return bool(tinta.sum() > 60 and hijau.sum() < 0.5 * tinta.sum())

    # ---------- langkah ----------
    def perlu(self, a):
        if not self.m.cfg["tagih"] or self.m.jam.time() < self.lagi or self.ikon(a) is None:
            return False
        if self._hari_sama(a):
            return False
        self._tanggal_kini = self.tanggal(a)
        return True

    def _buka(self, a):
        """Halaman buku yang sedang dikerjakan, atau None."""
        m, tunggu = self.m, self.m.belanja._tunggu
        if a is None or not self.di_buku(a):
            titik = self.ikon(a) if a is not None else None
            if titik is None:
                return None
            m.hp.ketuk(*titik)
            a = tunggu(self.di_buku, 4)
            if a is None:
                return None
        m.jam.sleep(0.4)
        for _ in range(self.halaman):
            m.hp.seret(1200, 790, 1200, 510, 500)
            m.jam.sleep(0.5)
        return m._frame()

    def _tutup_hp(self):
        """Tutup HP. Frame sesudahnya: buku atau warung."""
        m = self.m
        for _ in range(5):
            a = m._frame()
            if a is None or not self.di_hp(a):
                break
            m.hp.ketuk(*TUTUP_HP)
            m.jam.sleep(0.7)
        return m.belanja._tunggu(lambda a: self.di_buku(a) or self.ikon(a), 2)

    def _halus(self, a):
        """Tekan "Tagih halus" di chat. True kalau tombolnya hilang sesudah ditekan."""
        m, ada = self.m, lambda a: m.bawaan.tombol(a, ["Tagih halus", "Tagih tegas"]).get("Tagih halus")
        for _ in range(2):
            titik = ada(a)
            if not titik:
                return False
            m.hp.ketuk(*titik)
            b = m.belanja._tunggu(lambda a: not ada(a), 2.5)
            if b is not None:
                m.jam.sleep(0.6)
                return True
            a = m._frame()
        return False

    def kerja(self, a):
        m, mulai = self.m, self.m.jam.time()
        m.status = "menagih utang"
        beres, jumlah = False, 0
        try:
            beres, jumlah = self._semua(a, mulai + self.LAMA)
        finally:
            for _ in range(5):
                a = m._frame()
                if a is None:
                    break
                if self.di_hp(a):
                    m.hp.ketuk(*TUTUP_HP)
                elif self.di_buku(a):
                    m.hp.ketuk(*TUTUP)
                else:
                    break
                m.jam.sleep(0.7)
            if beres:
                self.hari, self.halaman, self.lewat, self.gagal = self._tanggal_kini, 0, 0, 0
                m.catat(f"utang: {jumlah} orang ditagih halus" if jumlah else "utang: tidak ada yang perlu ditagih sekarang")
            else:
                self.gagal += 1
                self.lagi = m.jam.time() + min(600, 20 * 2 ** self.gagal)
                m.catat("buku hutang belum selesai diperiksa, dilanjutkan nanti")

    def _semua(self, a, batas):
        """(sudah sampai akhir, banyaknya yang ditagih)."""
        m, jumlah = self.m, 0
        while m.jalan and m.jam.time() < batas:
            a = self._buka(a)
            if a is None or not self.di_buku(a):
                return False, jumlah
            cap = self.cap(a)
            if self.lewat >= len(cap):
                if not self.masih_ada(a) or self.halaman >= 6:
                    return True, jumlah
                # Gulung selalu dari atas lagi, supaya halamannya pasti.
                m.hp.ketuk(*TUTUP)
                self.halaman, self.lewat = self.halaman + 1, 0
                a = m.belanja._tunggu(self.ikon, 3)
                continue
            m.hp.ketuk(*cap[self.lewat])
            b = m.belanja._tunggu(self.di_hp, 4)
            if b is None:
                return False, jumlah
            m.jam.sleep(0.5)
            b = m._frame()
            if b is not None and self._halus(b):
                jumlah += 1
                m.catat("utang: tagih halus")
            else:                           # sudah ditagih hari ini, atau chatnya lain
                m.catat("utang: di chat ini tidak ada tombol Tagih halus, dilewati")
            a = self._tutup_hp()
            # Kalau capnya hilang sesudah ditagih, urutannya maju sendiri. Kalau tetap ada, lewati.
            a = self._buka(a)
            if a is None or not self.di_buku(a):
                self.lewat += 1
                return False, jumlah
            if len(self.cap(a)) >= len(cap):
                self.lewat += 1
            if self.halaman:                # _buka menggulung lagi, jadi mulai dari buku yang baru dibuka
                m.hp.ketuk(*TUTUP)
                a = m.belanja._tunggu(self.ikon, 3)
        return False, jumlah
