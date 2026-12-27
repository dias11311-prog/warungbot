"""Minigame Memancing di Sungai.

Fase: bidik (lama tahan = jarak, posisi jari = kiri-kanan), tunggu, ketuk saat
tanda seru, lalu tahan-lepas supaya tegangan senar tetap di zona hijau.
Koordinat di berkas ini memakai skala 1600x720 (layar asli dibagi 1,5).
"""
import json
import os

import numpy as np

from baca import potongan

S = 1.5
POROS_X, CAKRAWALA, Y_DEKAT = 901, 330, 566        # titik hilang perspektif dan garis 4 m
# lama tahan (detik) -> tinggi cincin bidik di layar, diukur dari rekaman
TAHAN = ((0.0, 566), (0.10, 558), (0.16, 548), (0.26, 523), (0.36, 513), (0.46, 504), (0.54, 493),
         (0.61, 484), (0.68, 478), (0.75, 466), (0.85, 459), (0.95, 447), (1.05, 442), (1.12, 437), (1.27, 426))
# Tampilan baru, diukur per frame dari 5 lemparan (selisih paling besar 1 px): cincinnya menuju titik lain.
POROS_BARU, CAKRAWALA_BARU, Y_BARU = 758, 125, 568
TAHAN_BARU = ((0.0, 568), (0.1, 552.3), (0.2, 537), (0.3, 522.7), (0.4, 509.6), (0.5, 497.7), (0.6, 485.7), (0.7, 475),
              (0.8, 464.7), (0.9, 454.7), (1.0, 445.7), (1.1, 436), (1.2, 427.7), (1.233, 425), (1.267, 423), (1.333, 421.3))
NAIK, TURUN = 420, 380                              # laju tegangan (px layar asli per detik)
TEGANG_KIRI, TEGANG_AMAN, TEGANG_KANAN = 925, 1195, 1424
LEBAR_BIDIK = (500, 545)                            # lebar tulisan "Tahan layar untuk membidik"


BENTUK = 0.65                                       # kemiripan minimal bulatan ikan di tampilan baru
# Yang dibaca selagi menunggu ikan: baris tulisan dan panel tegangan. Letaknya bisa geser sedikit.
PETAK_BIDIK = [(560, 860, 370, 1780)]               # airnya saja, selagi mengikuti cincin bidik
PETAK_CEPAT = [(383, 438, 780, 1500), (470, 582, 850, 1430)]


def waktu_tahan(y, baru=True):
    """Lama tahan menurut rekaman supaya cincinnya sampai di tinggi `y`."""
    tabel = TAHAN_BARU if baru else TAHAN
    return float(np.interp(-y, [-y for _, y in tabel], [t for t, _ in tabel]))


class Mancing:
    nama = "mancing"

    def __init__(self, mesin):
        self.m = mesin
        self.berkas = os.path.join(mesin.folder, "pancing3.json")
        try:
            with open(self.berkas) as f:
                d = json.load(f)
                self.gain = min(1.6, max(0.6, float(d["gain"])))
                self.telat = min(0.4, max(-0.4, float(d.get("telat", 0))))
        except (OSError, ValueError, KeyError, TypeError):
            self.gain, self.telat = 1.0, 0.0        # telat: dipelajari dari tempat jatuhnya pelampung
        self.jatuh = None                   # (sasaran, layar sebelum melempar, kapan) selagi pelampungnya belum diukur
        self.gagal = 0
        self.laju, self.tunda, self.lama = 1.0, 0.0, None    # gerak cincin dibanding rekaman lama, dipelajari tiap lemparan
        self.jauh = None                    # sejak kapan bulatan emas di luar jangkauan
        self.lihat = 0.0                    # kapan layar yang dipakai memilih ikan dibaca
        self.kilat = None                   # bisa mengetuk tanpa program `input` yang lambat
        self.incar, self.abaikan = 0, 0.0   # lemparan beruntun ke bulatan emas yang belum kena

    def kenal(self, a):
        return self.m.bawaan.ada_judul(a, "mancing")

    # ---------- baca ----------
    @staticmethod
    def fase(a):
        r = a[383:438, 780:1500].astype(np.int16)
        if Mancing.tegangan(a) is not None:
            return "tarik"
        putih = r.min(2) > 225
        emas = (r[..., 0] > 230) & (r[..., 1] > 170) & (r[..., 2] < 120)
        # Yang dihitung lebar tulisan, bukan isinya.
        lebar = lambda m: int(np.ptp(np.where(m.sum(0) > 1)[0])) if (m.sum(0) > 1).sum() > 20 else 0
        e, p = lebar(emas[:, 120:620]), lebar(putih)
        # "SEKARANG! KETUK!" huruf besar semua. "Dapat Ikan mujair!" hampir sama lebar, tapi huruf p-nya turun.
        if 308 < e < 360:
            baris = np.where(emas[:, 120:620].sum(1) > 2)[0]
            return "ketuk" if np.ptp(baris) < 36 else "pesan"
        if e > 60:
            return "pesan"
        if LEBAR_BIDIK[0] < p < LEBAR_BIDIK[1]:
            return "bidik"
        return "tunggu"

    @staticmethod
    def tegangan(a):
        """Posisi penanda tegangan senar (x layar asli), None kalau panelnya tidak ada."""
        for y in (510, 490, 530, 472, 548):
            r = a[y:y + 32, 850:1430].astype(np.int16)
            hijau = (r[..., 1] > 170) & (r[..., 0] < 130)
            if hijau.sum() < 1500:
                continue
            merah = (r[..., 0] > 220) & (r[..., 1] < 140) & (r[..., 2] < 150)
            x = np.where((r.min(2) > 215).sum(0) > 20)[0]
            if merah.sum() >= 800 and len(x):
                return 850 + float(x.mean())
        return None

    @staticmethod
    def energi(a):
        r = a[294, 552:908].astype(np.int16)
        hijau = np.where((r[:, 1] > 150) & (r[:, 0] < 140))[0]
        # Batangnya berubah warna saat rendah, jadi ujung isi dicari lewat terang.
        terang = np.where(r.max(1) > 120)[0]
        x = hijau if len(hijau) else terang
        return (int(x[-1]) + 1) / 356 if len(x) else 0.0

    @staticmethod
    def ikan(a):
        """Bayangan ikan di air: [(x, y)] skala 1600x720."""
        k = 4
        b = a[588:894, 440:1750].astype(np.float32)
        t, l = b.shape[0] // k, b.shape[1] // k
        b = b[:t * k, :l * k].reshape(t, k, l, k, 3).mean((1, 3))
        g = b.mean(2)
        yy, xx = np.mgrid[:t, :l]
        tangan = (yy * k + 588 > 765) & (abs(xx * k + 440 - 1230) < 330)
        bukan_air = tangan | (b[..., 0] - b[..., 2] > 62) | (g < 38) | (b.min(2) > 185)
        integral = lambda m: np.pad(m, ((1, 0), (1, 0))).cumsum(0).cumsum(1)

        def kotak_rata(m, r):
            """Rata-rata kotak (2r+1)^2, tepi dipotong."""
            i = integral(np.pad(m, r, mode="edge"))
            d = 2 * r + 1
            return (i[d:, d:] - i[:-d, d:] - i[d:, :-d] + i[:-d, :-d]) / d ** 2
        dalam, luar = kotak_rata(g, 3), (kotak_rata(g, 8) * 289 - kotak_rata(g, 5) * 121) / 168
        kotor = kotak_rata(bukan_air.astype(np.float32), 5)
        ragam = kotak_rata(g * g, 3) - dalam ** 2
        skor = np.where((kotor < 0.02) & (ragam < 90), luar - dalam, 0)
        hasil = []
        while len(hasil) < 6:
            y, x = np.unravel_index(int(skor.argmax()), skor.shape)
            if skor[y, x] < 16:
                break
            hasil.append(((440 + (x + .5) * k) / S, (588 + (y + .5) * k) / S))
            skor[max(0, y - 9):y + 10, max(0, x - 9):x + 10] = 0
        return hasil

    @staticmethod
    def istimewa(a):
        """Bulatan emas/kuning/pink di air: [(x, y)] skala 1600x720, yang terbesar dulu.

        Belum pernah ada rekamannya, jadi syaratnya: warnanya mencolok dan dikelilingi air.
        """
        k = 4
        b = a[588:894, 440:1750].astype(np.float32)
        t, l = b.shape[0] // k, b.shape[1] // k
        b = b[:t * k, :l * k].reshape(t, k, l, k, 3).mean((1, 3))
        r, g, u = b[..., 0], b[..., 1], b[..., 2]
        yy, xx = np.mgrid[:t, :l]
        tangan = (yy * k + 588 > 765) & (abs(xx * k + 440 - 1230) < 330)
        emas = (r > 165) & (g > 115) & (r - u > 75) & (g - u > 35)
        pink = (r > 165) & (r - g > 45) & (u - g > 5)
        warna = (emas | pink) & ~tangan
        air = ~tangan & ~warna & (r - u < 45)
        hasil = []
        for x, y, p in potongan(warna):
            h, w = p.shape
            if not (7 <= w <= 60 and 3 <= h <= 40 and 0.7 < w / h < 6 and p.sum() >= 20):
                continue
            y0, y1, x0, x1 = y - 4, y + h + 4, x - 4, x + w + 4
            if y0 < 0 or x0 < 0 or y1 > t or x1 > l:
                continue
            tepi = np.ones((h + 8, w + 8), bool)
            tepi[3:-3, 3:-3] = False
            if air[y0:y1, x0:x1][tepi].mean() > 0.85:
                hasil.append((int(p.sum()), (440 + (x + w / 2) * k) / S, (588 + (y + h / 2) * k) / S))
        return [(x, y) for _, x, y in sorted(hasil, reverse=True)]

    def _simpan(self):
        with open(self.berkas, "w") as f:
            json.dump({"gain": self.gain, "telat": self.telat}, f)

    @staticmethod
    def pelampung(a, awal):
        """Titik pelampung merah di air sesudah dilempar, skala 1600x720. None kalau tidak yakin."""
        p, q = a[580:800, 370:1780].astype(np.int16), awal[580:800, 370:1780].astype(np.int16)
        merah = lambda r: (r[..., 0] > 150) & (r[..., 0] > 2.2 * r[..., 1]) & (r[..., 0] > 2.2 * r[..., 2])
        calon = [(int(k.sum()), x + k.shape[1] / 2, y + k.shape[0]) for x, y, k in potongan(merah(p) & ~merah(q))
                 if 6 <= k.shape[1] <= 40 and 4 <= k.shape[0] <= 40 and k.mean() > 0.45]
        if len(calon) != 1:
            return None                     # tidak ada, atau ada benda merah lain: jangan menebak
        return (370 + calon[0][1]) / S, (580 + calon[0][2]) / S

    def ukur_jatuh(self, a):
        """Bandingkan tempat jatuhnya pelampung dengan sasaran, supaya lemparan berikutnya lebih pas."""
        ikan, awal, kapan = self.jatuh
        if self.m.jam.time() - kapan > 4:
            self.jatuh = None
            return
        p = self.pelampung(a, awal)
        if p is None:
            return
        self.jatuh = None
        dx, dy = p[0] - ikan[0], p[1] - ikan[1]
        self.m.catat(f"pelampung jatuh {abs(dx):.0f} px ke {'kanan' if dx > 0 else 'kiri'}, "
                     f"{abs(dy):.0f} px terlalu {'dekat' if dy > 0 else 'jauh'}")
        if abs(dx) > 160 or abs(dy) > 110 or not 415 < p[1] < 566:
            return                          # terlalu jauh untuk kesalahan bidik biasa
        self.telat = min(0.4, max(-0.4, self.telat + 0.6 * self.laju * (waktu_tahan(ikan[1]) - waktu_tahan(p[1] - 3))))
        self._simpan()

    @staticmethod
    def bulatan(a, petak=(360, 580, 1780, 900)):
        """Bulatan ikan di tampilan baru: (gelap, istimewa), masing-masing [(x, y)] skala 1600x720.

        Semua bulatan sama besar, jadi dicari lewat bentuknya: piringan rata dikelilingi air (pelampung merah-putih tidak rata). Kemiripannya
        tidak tergantung siang atau malam. Yang istimewa condong ke kuning/emas atau pink dibanding airnya.
        """
        k, (x0, y0, x1, y1) = 4, petak
        b = a[y0:y1, x0:x1].astype(np.float32)
        t, l = b.shape[0] // k, b.shape[1] // k
        b = b[:t * k, :l * k].reshape(t, k, l, k, 3).mean((1, 3))
        yy, xx = np.mgrid[-9:10, -9:10]
        jarak = np.hypot(xx, yy)
        dalam, luar = jarak < 4.6, (jarak > 6.3) & (jarak < 9)
        titik = [(y, x, True) for y, x in np.argwhere(dalam)] + [(y, x, False) for y, x in np.argwhere(luar)]
        n1, n2 = int(dalam.sum()), int(luar.sum())
        # Isi: r, g, b, terang, hangat (merah dikurang biru); dan kuadratnya, supaya kemiripan bentuk bisa dihitung untuk semua letak sekaligus.
        isi = np.concatenate([b, b.mean(2, keepdims=True), b[..., :1] - b[..., 2:]], 2)
        h, w = t - 18, l - 18
        s1, s2 = np.zeros((h, w, 5), np.float32), np.zeros((h, w, 5), np.float32)
        q, q1 = np.zeros((h, w, 5), np.float32), np.zeros((h, w, 5), np.float32)
        for y, x, d in titik:
            v = isi[y:y + h, x:x + w]
            if d:
                s1 += v
                q1 += v * v
            else:
                s2 += v
            q += v * v
        n = n1 + n2
        ragam = np.maximum(q / n - ((s1 + s2) / n) ** 2, 4)
        beda = s1 / n1 - s2 / n2
        mirip = beda * np.sqrt(n1 * n2) / n / np.sqrt(ragam)        # korelasi dengan bentuk piringan, -1..1
        rata = (q1 / n1 - (s1 / n1) ** 2)[..., :3].max(2) < 500
        gelap = np.where(rata & (beda[..., 3] < -7), -mirip[..., 3], 0)
        kuning, pink = beda[..., 0] - beda[..., 2], beda[..., 0] - beda[..., 1]
        langka = np.where(rata & (beda[..., 0] > 25) & (np.maximum(kuning, pink) > 30), mirip[..., 0], 0)
        # Bayangan ikan dewa keemasan, bukan hitam (kata pemain). Emas tua bisa lebih gelap dari airnya:
        # yang dilihat isinya hangat, sedangkan bayangan biasa cuma airnya yang digelapkan.
        hangat = rata & (s1[..., 4] / n1 > 14) & (beda[..., 4] > 26)
        langka = np.maximum(langka, np.where(hangat, mirip[..., 4], 0))
        cy, cx = np.mgrid[:h, :w]
        langka[(y0 + (cy + 9.5) * k > 745) & (np.abs(x0 + (cx + 9.5) * k - 1200) < 400)] = 0   # warna kulit tangan

        def puncak(skor, batas):
            skor, hasil = skor.copy(), []
            while len(hasil) < 8:
                y, x = np.unravel_index(int(skor.argmax()), skor.shape)
                if skor[y, x] < batas:
                    return hasil
                hasil.append(((x0 + (x + 9.5) * k) / S, (y0 + (y + 9.5) * k) / S))
                skor[max(0, y - 9):y + 10, max(0, x - 9):x + 10] = 0
            return hasil
        emas = Mancing.emas(b, x0, y0)
        return ([p for p in puncak(gelap, BENTUK) if all(np.hypot(p[0] - q[0], p[1] - q[1]) > 22 for q in emas)],
                emas + [p for p in puncak(langka, BENTUK) if all(np.hypot(p[0] - q[0], p[1] - q[1]) > 45 for q in emas)])

    @staticmethod
    def emas(b, x0, y0):
        """Bulatan emas ikan legendaris. Lebih besar dari bulatan hitam, tepinya berpendar, dan terangnya naik turun.

        b: air yang sudah diperkecil 4x; x0, y0: letak pojoknya di layar.
        """
        hangat = b[..., 0] - b[..., 2]
        beda = hangat - np.median(hangat)
        m = (beda > 28) & (b[..., 0] > np.median(b[..., 0]) + 6) & (b[..., 1] > b[..., 2] + 30)
        yy, xx = np.mgrid[:m.shape[0], :m.shape[1]]
        m &= ~((y0 + yy * 4 > 745) & (np.abs(x0 + xx * 4 - 1200) < 400))       # tangan
        hasil = []
        for x, y, p in potongan(m):
            h, w = p.shape
            if 13 <= w <= 30 and 13 <= h <= 30 and 0.7 < w / h < 1.45 and p.mean() > 0.6:
                hasil.append((float(beda[y:y + h, x:x + w][p].mean()), (x0 + (x + w / 2) * 4) / S, (y0 + (y + h / 2) * 4) / S))
        return [(x, y) for _, x, y in sorted(hasil, reverse=True)]

    @staticmethod
    def cincin(a):
        """Titik tengah cincin bidik, atau None."""
        # Hanya di atas gulungan pancing (warnanya mirip).
        r = a[560:755, 430:1750].astype(np.int16)
        m = (r[..., 0] > 205) & (r[..., 1] > 155) & (r[..., 1] < 228) & (r[..., 2] < 135) & \
            (r[..., 0] - r[..., 2] > 95)
        for x, y, p in potongan(m):
            h, w = p.shape
            if w >= 34 and 1.6 < w / h < 4.5:
                return (430 + x + w / 2) / S, (560 + y + h / 2) / S
        return None

    @staticmethod
    def cincin_tampilan_baru(a):
        """Titik tengah cincin bidik. Cincinnya berlubang; bulatan emas padat, jadi tidak tertukar."""
        r = a[560:860, 370:1780].astype(np.int16)
        m = (r[..., 0] > 235) & (r[..., 1] > 175) & (r[..., 2] < 140) & (r[..., 0] - r[..., 2] > 110)
        for x, y, p in potongan(m):
            h, w = p.shape
            if w >= 34 and 1.7 < w / h < 2.6 and p.mean() < 0.45 and y + h < 299:
                return (370 + x + w / 2) / S, (560 + y + h / 2) / S
        return None

    def cincin_baru(self, a, awal):
        """Cincin bidik dicari dari yang berubah jadi emas sejak sebelum layar ditahan."""
        if self.m.hp.baru:
            return self.cincin_tampilan_baru(a)
        c = self.cincin(a)
        if c:
            return c
        r, q = a[560:800, 370:1780].astype(np.int16), awal[560:800, 370:1780].astype(np.int16)
        m = (r[..., 0] > 190) & (r[..., 1] > 140) & (r[..., 0] - r[..., 2] > 70) & (np.abs(r - q).max(2) > 50)
        y, x = np.nonzero(m)
        if len(x) < 40:
            return None
        (x0, x1), (y0, y1) = np.percentile(x, (3, 97)), np.percentile(y, (3, 97))
        if not (30 < x1 - x0 < 260 and y1 - y0 < 110):
            return None
        return (370 + (x0 + x1) / 2) / S, (560 + (y0 + y1) / 2) / S

    # ---------- main ----------
    def bidik(self, a, ikan, x, t):
        """Tahan layar, ikuti cincinnya, geser jari sampai lurus ke ikan, lepas saat jaraknya pas.

        t: lama tahan menurut rekaman lama, dipakai selama cincinnya belum kelihatan.
        False kalau Android-nya tidak bisa menahan sambil membaca layar.
        """
        m, jam = self.m, self.m.jam
        baru, dulu, renang, tuju = bool(m.hp.baru), ikan, 0.0, ikan[0]
        px, cy, yd = self.poros()
        waktu = lambda y: waktu_tahan(y, baru)
        mulai = jam.time()
        if not m.hp.mulai_tahan(x * S, 560 * S):
            return False
        perintah = jam.time() - mulai
        telat = min(0.15, perintah * 0.6)                   # perintah sampai ke game terlambat segini
        mulai += telat
        lepas, jejak, laju = mulai + self.tunda + self.laju * t + self.telat, [], self.laju
        try:
            while jam.time() - mulai < 2.5:
                t1 = jam.time()
                if self.lama and lepas - telat - t1 < self.lama * 1.2:
                    jam.sleep(max(0, lepas - telat - t1))   # tidak sempat membaca layar sekali lagi
                    break
                b = m._frame(PETAK_BIDIK)
                lama = jam.time() - t1
                c = self.cincin_baru(b, a) if b is not None else None
                if c and c[1] > 370:
                    saat = t1 + lama * 0.4
                    jejak.append((saat, waktu(c[1])))
                    if len(jejak) > 1 and jejak[-1][1] - jejak[0][1] > 0.12:
                        laju = min(2.0, max(0.5, (saat - jejak[0][0]) / (jejak[-1][1] - jejak[0][1])))
                    ikan = self.ikuti(b, ikan, c)
                    if baru and ikan is not dulu and saat - self.lihat > 0.35:
                        # Ikannya berenang terus selagi pelampungnya terbang: bidik ke depannya sedikit.
                        renang = min(35, max(-35, (ikan[0] - dulu[0]) / (saat - self.lihat)))
                    tuju = ikan[0] + 0.8 * renang
                    lepas = saat + laju * (waktu(ikan[1]) - waktu(c[1])) + self.telat
                    asli = (c[0] - px) * (yd - cy) / (c[1] - cy)    # arah cincin, diukur di garis terdekat
                    if abs(x - px) > 60 and 0.4 < asli / (x - px) < 2.5:
                        self.gain = min(1.6, max(0.6, 0.5 * self.gain + 0.5 * asli / (x - px)))
                    mau = (tuju - px) * (yd - cy) / (ikan[1] - cy)
                    # Menggeser jari makan waktu: jangan sampai pelepasannya jadi telat.
                    if abs(mau - asli) > 10 and lepas - telat - jam.time() > perintah * 1.1 + 0.03:
                        x = min(max(x + (mau - asli) / self.gain, 300), 1160)
                        m.hp.geser_tahan(x * S, 560 * S)
                sisa = lepas - telat - jam.time()
                if sisa < lama * 1.3 + 0.05:
                    jam.sleep(max(0, sisa))
                    break
        finally:
            m.hp.lepas(x * S, 560 * S)
        if jejak:
            self.laju, self.lama = laju, lama
            self.tunda = min(0.4, max(-0.2, jejak[-1][0] - laju * jejak[-1][1] - mulai))
            self._simpan()
        else:
            m.catat("cincin bidik tidak kelihatan, lemparan pakai hitungan")
        if m.hp.baru:
            self.jatuh = (tuju, ikan[1]), a, jam.time()
        return True

    def poros(self):
        """(x titik hilang, y titik hilang, y garis terdekat) untuk tampilan yang sedang dipakai."""
        return (POROS_BARU, CAKRAWALA_BARU, Y_BARU) if self.m.hp.baru else (POROS_X, CAKRAWALA, Y_DEKAT)

    def ikuti(self, b, ikan, c):
        """Bulatannya bisa bergeser selagi membidik: pakai letak terbarunya, selama cincin belum menutupinya."""
        x, y = int(ikan[0] * S), int(ikan[1] * S)
        petak = max(370, x - 104), max(560, y - 90), min(1780, x + 104), min(860, y + 90)
        if not self.m.hp.baru or abs(c[1] - ikan[1]) < 34 or petak[3] - petak[1] < 100 or petak[2] - petak[0] < 100:
            return ikan
        dekat = [p for q in self.bulatan(b, petak) for p in q if abs(p[0] - ikan[0]) < 26 and abs(p[1] - ikan[1]) < 16]
        return min(dekat, key=lambda p: abs(p[0] - ikan[0]) + abs(p[1] - ikan[1])) if dekat else ikan

    def lempar(self, a, waktu=None):
        m, cfg = self.m, self.m.cfg
        waktu = m.jam.time() if waktu is None else waktu
        if m.hp.baru:
            gelap, langka = self.bulatan(a)
        else:
            gelap, langka = None, self.istimewa(a)
        if not langka:
            self.incar = 0
        if m.jam.time() < self.abaikan:
            langka = []
        ikan = langka[:1] or (self.ikan(a) if gelap is None else gelap)
        if not ikan:
            m.jam.sleep(0.3)
            return False
        px, cy, yd = self.poros()
        jari = lambda i: px + ((i[0] - px) * (yd - cy) / (i[1] - cy)) / self.gain
        atas = 421 if m.hp.baru else 428
        bisa = [i for i in ikan if 300 < jari(i) < 1160 and atas < i[1] < 560]
        if langka and not bisa:             # yang emas masih di luar jangkauan: tunggu dulu, jangan buang waktu ke yang hitam
            self.jauh = self.jauh or m.jam.time()
            if m.jam.time() - self.jauh > 5:
                bisa = [i for i in gelap or [] if 300 < jari(i) < 1160 and atas < i[1] < 560]
        if not bisa:                        # melempar asal cuma membuang 5 energi: tunggu yang masuk jangkauan
            m.jam.sleep(0.2)
            return False
        self.jauh = None
        # Ikan yang paling dekat ke tengah jangkauan paling mudah kena.
        i = min(bisa, key=lambda i: abs(i[1] - 480))
        if i in langka:
            self.incar += 1
            m.catat("ada bulatan emas/pink, itu yang diincar", self.incar == 1)
            if self.incar >= 6:             # berkali-kali tidak kena: mungkin bukan ikan
                self.incar, self.abaikan = 0, m.jam.time() + 90
        if m.jam.time() - waktu > 0.6:      # layarnya sudah basi: kalau pancingnya terlanjur dilempar, tahan = ikannya kabur
            b = m._frame(PETAK_CEPAT)
            if b is None or self.fase(b) != "bidik":
                return False
        self.lihat = waktu + 0.05
        x = min(max(jari(i), 300), 1160)
        t = waktu_tahan(i[1], bool(m.hp.baru)) + cfg["mancing_geser_detik"]
        ms = int(1000 * max(0.06, t))
        m.catat(f"lempar pancing, tahan {ms} ms")
        if self.bidik(a, i, x, ms / 1000):
            return True
        proses = m.hp.tahan_latar(x * S, 560 * S, ms)
        c = self.cincin(m.hp.layar()) if ms > 450 else None
        m.hp.tunggu(proses)
        if c and abs(x - px) > 60 and c[1] > 390:
            g = (c[0] - px) * (yd - cy) / (c[1] - cy) / (x - px)
            if 0.2 < g < 4:
                self.gain = 0.5 * self.gain + 0.5 * g
                self._simpan()

    def tarik(self, a, waktu):
        m = self.m
        p = self.tegangan(a) - TURUN * (m.jam.time() - waktu)
        lama = (TEGANG_AMAN - max(p, TEGANG_KIRI - 60)) / NAIK
        if lama > 0.06:
            m.hp.tahan(1200, 850, int(1000 * min(lama, 0.7)))

    def kerja(self, a):
        m = self.m
        if not m.cfg["mancing"]:
            m.status = "mancing: kamu yang main (bot tidak ikut)"
            m.jam.sleep(0.5)
            return
        m.status = "mancing"
        mulai = m.jam.time()
        if self.kilat is None:
            self.kilat = bool(m.hp.siap_kilat())
        try:
            self._main(mulai)
        finally:
            if self.kilat:
                m.hp.layar_selesai()

    def _main(self, mulai):
        m = self.m
        sudah_lempar = diketuk = False
        cepat = None                        # sesudah melempar cukup baca tulisan dan panel tegangan
        siaga = False                       # pelampung di air: baca layar serapat mungkin
        while m.jalan and m.cfg["mancing"] and m.jam.time() - mulai < 120:
            waktu = m.jam.time()
            a = m._frame(cepat, siaga)
            if a is None or not self.kenal(a):
                return
            f = self.fase(a)
            if siaga and f != "tunggu" and f != "ketuk":
                siaga = False
                m.hp.layar_selesai()
            if self.jatuh and f != "tunggu":
                self.jatuh = None
            elif self.jatuh and waktu - self.jatuh[2] > 1.2:
                self.ukur_jatuh(a)
            if cepat and not self.jatuh:
                cepat = PETAK_CEPAT
            if f == "ketuk":
                # Ikan emas cuma memberi 0,36 detik. Ketukan kilat dulu; kalau tulisannya masih ada, cara biasa.
                if diketuk or not (self.kilat and m.hp.ketuk_kilat()):
                    m.hp.ketuk(1200, 850)
                diketuk = True
                if siaga:
                    m.hp.layar_selesai()    # gambar yang diambil sebelum diketuk jangan dipakai
            elif f == "tarik":
                self.gagal = self.incar = 0
                self.tarik(a, waktu)
            elif f == "bidik":
                if sudah_lempar:
                    return                          # satu lemparan selesai, putaran baru
                if self.energi(a) < m.cfg["mancing_energi_min"] / 100:
                    m.catat("energi menipis, berhenti mancing", True)
                    m.hp.ketuk(568, 409)            # tombol Selesai
                    m.jam.sleep(2)
                    return
                if self.lempar(a, waktu) is False:
                    return
                cepat = PETAK_CEPAT + PETAK_BIDIK * bool(self.jatuh)
                self.gagal += 1
                sudah_lempar = True
                m.jam.sleep(0.8)
            else:
                siaga = bool(self.kilat)            # juga kalau pemainnya sendiri yang melempar
                m.jam.sleep(0.005)
