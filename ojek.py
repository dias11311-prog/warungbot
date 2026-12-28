"""Ngojol (OjekKampung): menyetir, menghindar, mengambil koin, dan isi bensin kalau habis.

Jalannya selalu lurus dan kameranya tidak berputar, jadi gambar bisa dibuka jadi peta dari atas:
- titik hilangnya tetap di (1200, 351); tinggi di bawahnya disebut h
- letak samping v = (x - 1200) / h - c; c = geseran kamera; tepi jalan +-0,885, tiga lajur di -0,59 0 0,59
- jarak q = 1000 / h, berkurang tetap sekitar 3,9 per detik; bagian depan motor kira-kira di q 2,3
Semua angka itu diukur dari rekaman pemain. Koordinat piksel layar 2400x1080.
"""
import threading

import numpy as np

from baca import potongan
from layar import abu, cari_teks
from sampingan import Lomba

X0, Y0 = 1200, 351
TEPI, LAJUR = 0.885, (-0.59, 0.0, 0.59)
W = np.arange(-0.9, 0.9001, 0.0125)
Q = np.arange(1.45, 8.6, 0.05)
H = 1000 / Q
LAJU, SAMPING = 3.9, 2.1                    # q per detik; pindah samping per detik (joystick penuh)
KAMERA, IKUT = 3.3, 0.515                   # kamera mengejar -0,515 x letak motor, 3,3 per detik
DEPAN, BELAKANG = 2.45, 1.3                 # benda bisa tertabrak selama ada di antara dua jarak ini
KOIN = 2.3                                  # jarak saat koin terambil
SOROT = np.array((0.675, 0.6, 0.43), np.float32)    # arah warna sorot lampu jalan di aspal malam
GAGANG, JAUH, REM = (289, 909), 105, (2130, 945)
PANJANG = {"rintangan": 0.45, "kendaraan": 1.3}       # rintangan: lubang dan polisi tidur, selebar satu lajur


def kotak_rata(m, ry, rx):
    p = np.pad(m.astype(np.float32), ((ry + 1, ry), (rx + 1, rx))).cumsum(0).cumsum(1)
    d, e = 2 * ry + 1, 2 * rx + 1
    return (p[d:, e:] - p[:-d, e:] - p[d:, :-e] + p[:-d, :-e]) / (d * e)


def geseran(a):
    """(c, nilai): geseran kamera dari letak garis putih jalan."""
    h = np.arange(150, 690, 9)
    v = np.arange(-1.7, 1.7, 0.006)
    x = (X0 + v[None] * h[:, None]).astype(int)
    ok = (x > 130) & (x < 2270)
    g = a[(Y0 + h)[:, None], x.clip(0, 2399)].min(2).astype(np.int16)
    d = np.zeros_like(g)
    k = 5
    d[:, k:-k] = g[:, k:-k] - np.maximum(g[:, 2 * k:], g[:, :-2 * k])
    s = np.convolve(np.where(ok, d.clip(0, 60), 0).sum(0), np.ones(3), "same")
    c = np.arange(-0.6, 0.6, 0.006)
    n = sum(np.interp(c + o, v, s) * b for o, b in ((-TEPI, 1), (TEPI, 1), (-0.295, 0.7), (0.295, 0.7)))
    i = int(n.argmax())
    return float(c[i]), float(n[i]) / len(h)


def dari_atas(a, c):
    y = (Y0 + H).astype(int)[:, None]
    x = (X0 + (W[None] + c) * H[:, None]).astype(int).clip(0, 2397)
    return ((a[y, x].astype(np.int16) + a[y, x + 2] + a[y - 2, x] + a[y - 2, x + 2]) // 4).astype(np.int16)


def runtun(m):
    """[(awal, akhir)] deretan True."""
    i = np.flatnonzero(np.diff(np.concatenate(([0], m.astype(np.int8), [0]))))
    return list(zip(i[::2], i[1::2]))


def warna_aspal(b, ingat):
    """(warna biasa, warna tergelap) aspal tiap jarak. `ingat`: catatan beberapa gambar terakhir.

    Truk di dekat motor bisa menutupi lebih dari separuh jalan, jadi satu gambar saja tidak cukup.
    """
    jalan = b[:, np.abs(W) < 0.84]
    n = np.arange(len(b))

    def halus(x):
        y = np.median(x[np.clip(n[::4, None] + np.arange(-14, 15, 2), 0, len(b) - 1)], 1)
        return np.stack([np.interp(n, n[::4], y[:, k]) for k in range(3)], 1)
    kini = np.stack([halus(np.median(jalan, 1)), halus(np.percentile(jalan[:, ::3], 15, axis=1))]).astype(np.float32)
    if ingat is None:
        return kini
    ingat.append(kini)
    del ingat[:-15]
    return np.median(ingat, 0)


def lihat(a, c, p=None, ingat=None):
    """Isi jalan dari satu gambar: (benda, koin). benda: [{jenis, v0, v1, q}], koin: [(v, q)]."""
    b = dari_atas(a, c)
    aspal, dasar = warna_aspal(b, ingat)[:, :, None]
    d = b - aspal
    malam = float(aspal[..., 2].mean()) > float(aspal[..., 0].mean())
    if malam:                               # sorot lampu jalan: terang ke satu arah warna saja
        e = b - dasar
        s = (e @ SOROT).clip(0, 185)[..., None]
        beda = np.abs(e - s * SOROT).max(2) > 21
    else:
        beda = (np.abs(d - d.mean(2, keepdims=True)).max(2) > 22) | (np.abs(d).max(2) > 38)
    k = np.minimum(b[..., 0], b[..., 1]) - b[..., 2]
    ka = np.minimum(aspal[..., 0], aspal[..., 1]) - aspal[..., 2]
    kuning = (k - ka > 42) & (b[..., 0] - b[..., 1] < 50) & (b[..., 0] > 120)
    jingga = (b[..., 0] - b[..., 2] > 90) & (b[..., 0] - b[..., 1] > 48) & (b[..., 1] - b[..., 2] > 20) & (d[..., 0] > 40) & \
        (1.4 * (b[..., 1] - b[..., 2]) > b[..., 0] - b[..., 1])
    if p is not None:                       # motor sendiri dan tulisan "+Rp500 tip" di depannya
        beda &= ~((np.abs(W - p) < 0.19)[None] & (H > 330)[:, None])
        emas = (b[..., 0] - b[..., 2] > 45) & (b[..., 0] - b[..., 1] < 75) & (np.abs(W - p) < 0.42)[None] & \
            ((H > 365) & (H < 480))[:, None]
        beda &= kotak_rata(emas, 2, 3) < 0.04
        kuning &= ~((np.abs(W - p) < 0.42)[None] & ((H > 385) & (H < 470))[:, None])
    dalam = np.abs(W) < 0.84
    benda, koin = [], []

    # Polisi tidur: garis kuning yang memenuhi lajurnya. Selalu ada satu lajur yang kosong.
    # Dibandingkan juga dengan aspal di depan-belakangnya, karena di bawah lampu jalan warnanya pudar.
    # Mobil merah tidak ikut: hijaunya jauh lebih kecil daripada merahnya.
    kabut = 26 if malam else np.interp(Q, (3.6, 5), (24, 11))[:, None]
    tua = 1.4 * (b[..., 1] - b[..., 2]) > b[..., 0] - b[..., 1]
    pita = (kuning | ((k - kotak_rata(k, 14, 0) > kabut) & (b[..., 0] > b[..., 2]))) & tua
    for v in LAJUR:
        lajur = np.abs(W - v) < 0.22
        isi = kotak_rata((pita[:, lajur].mean(1) > 0.6)[:, None], 1, 0)[:, 0] > 0.3
        for i0, i1 in runtun(isi):
            if Q[i1 - 1] - Q[i0] < 1.3 and Q[i0] < 7.1:
                q = float(Q[min(i0 + 1, len(Q) - 1)])
                # Cincin lubang terbaca dua kali: tepi depan dan tepi belakangnya.
                if not any(o["v0"] == v - 0.33 and q - o["q"] < 0.7 for o in benda):
                    benda.append({"jenis": "rintangan", "v0": v - 0.33, "v1": v + 0.33, "q": q})
                daerah = slice(max(0, i0 - 3), i1 + 4), np.abs(W - v) < 0.36
                beda[daerah] = kuning[daerah] = False

    # Koin: bulatan kuning kecil yang berdiri sendiri.
    sisa = kotak_rata(kuning & dalam, 1, 3)
    while len(koin) < 6:
        baris = np.flatnonzero((sisa > 0.6).any(1))
        if not len(baris):
            break
        i = int(baris[0])                   # dari yang terdekat
        j = int(sisa[i].argmax())
        n = 3 + int(np.ceil(Q[i] * 0.16 / 0.05))        # tinggi koin di peta: makin jauh makin memanjang
        i0, i1, j0, j1 = max(0, i - 3), i + n, max(0, j - 13), j + 14
        petak = kuning[i0:i1, j0:j1]
        yy, xx = np.nonzero(petak)
        lebar = np.percentile(xx, 97) - np.percentile(xx, 3)
        luar = beda[i0:i1, max(0, j - 18):j + 19] & ~kuning[i0:i1, max(0, j - 18):j + 19]
        if 0.05 <= lebar * 0.0125 <= 0.24 and luar.mean() < 0.3:
            v, q = float(W[j0] + xx.mean() * 0.0125), float(Q[i0] + yy.mean() * 0.05)
            koin.append(((v + c) * 0.95 - c, q))
            beda[max(0, i0 - 2):i1 + 3, max(0, j0 - 2):j1 + 2] = False
        sisa[:i1 + 1, j0:j1] = 0

    # Sisanya: dari yang terdekat. Benda tinggi menutupi kolom layar yang sama di belakangnya.
    garis = np.abs(np.abs(W) - 0.295) < 0.045
    beda[:, ~dalam] = False
    kiri, kanan = np.roll(beda, 8, 1), np.roll(beda, -8, 1)
    beda[:, garis] = (kiri & kanan)[:, garis]
    padat = kotak_rata(beda, 1, 5)
    padat[:, ~dalam] = 0
    x = (W[None] + c) * H[:, None]
    for _ in range(9):
        baris = np.flatnonzero((padat > 0.5).any(1))
        if not len(baris):
            break
        i = int(baris[0])
        j = int(padat[i].argmax())
        # Lebar benda dari bagian bawahnya. Benda berdiri: kolom layarnya sama, jadi disamakan ke baris terbawah.
        atas = min(len(H), int(np.searchsorted(-H, -0.8 * H[i])) + 1)
        yy, xx = np.nonzero(beda[i:atas])
        letak = np.rint(((W[xx] + c) * H[i + yy] / H[i] - c - W[0]) / 0.0125).astype(int)
        kol = np.bincount(letak[(letak >= 0) & (letak < len(W))], minlength=len(W)) > 0.16 * (atas - i)
        kol = kotak_rata(kol[None], 0, 3)[0] > 0.4
        kol[j] = True
        r = next(r for r in runtun(kol) if r[0] <= j < r[1])
        v0, v1 = float(W[r[0]]), float(W[r[1] - 1])
        bagian = beda[i:i + 9, r[0]:r[1]]
        lubang = jingga[i:i + 9, r[0]:r[1]].sum() > 0.35 * max(1, bagian.sum()) and v1 - v0 > 0.18
        if lubang:                          # cincinnya melewati garis lajur; letaknya selalu di tengah lajur
            t = min(LAJUR, key=lambda v: abs(v - (v0 + v1) / 2))
            v0, v1 = t - 0.33, t + 0.33
        x0, x1 = (v0 + c) * H[i] - 0.04 * H[i], (v1 + c) * H[i] + 0.04 * H[i]
        tutup = (x >= x0) & (x <= x1) & ((H > (0.72 if lubang else 0.33) * H[i]) & (H <= H[i] + 1))[:, None]
        if v1 - v0 > 0.07:
            tengah, w = (v0 + v1) / 2, max(0.17, (v1 - v0) / 2)
            if not lubang:
                v0, v1 = tengah - w, tengah + w
            benda.append({"jenis": "rintangan" if lubang else "kendaraan", "v0": v0, "v1": v1, "q": float(Q[i])})
        tutup |= kotak_rata(tutup, 1, 3) > 0
        beda &= ~tutup
        padat = kotak_rata(beda, 1, 5) * dalam[None]
        padat[:i + 1, r[0]:r[1]] = 0
    # Di kejauhan malam hari sorot lampu masih mirip mobil. Yang di dekat roda itu motor sendiri.
    benda = [o for o in benda if o["jenis"] == "rintangan" or (o["q"] < (7.2 if malam else 8) and not (
        p is not None and o["q"] < 2 and abs((o["v0"] + o["v1"]) / 2 - p) < 0.25))]
    # Koin selalu di tengah lajur; kuning di ujung lubang itu kerucutnya.
    koin = [(v, q) for v, q in koin if min(abs(v - t) for t in LAJUR) < 0.2 and not any(
        o["jenis"] == "rintangan" and abs(o["q"] + 0.2 - q) < 0.6 and abs((o["v0"] + o["v1"]) / 2 - v) < 0.45 for o in benda)]
    return benda, koin


def letak_motor(a, c, tebak):
    """Letak samping motor di dekat `tebak`, None kalau tidak yakin."""
    b = dari_atas(a, c)
    aspal = np.median(b[:, np.abs(W) < 0.84], 1)[:, None]
    bawah, tengah = (H > 600) & (H <= 690), (H > 560) & (H <= 690)
    garis = np.abs(np.abs(W) - 0.295) < 0.035
    beda = (np.abs(b - aspal).max(2) > 28) & ~((b.min(2) > 140) & garis[None])
    merah = (b[..., 0] - b[..., 1] > 50) & (b[..., 0] - b[..., 2] > 35) & (b[..., 0] > 110)
    kol = beda[bawah].mean(0) + 2 * merah[tengah].mean(0)
    rata = lambda n: np.convolve(kol, np.ones(n) / n, "same")
    s = rata(7) - 0.5 * (np.roll(rata(3), 10) + np.roll(rata(3), -10)) - 0.8 * np.abs(W - tebak)
    s[(np.abs(W - tebak) > 0.3) | (np.abs(W) > 0.8)] = -9
    i = int(s.argmax())
    return float(W[i]) if s[i] > 0.3 else None


class Jalur:
    """Ingatan tentang benda di jalan, supaya tetap tahu waktu tibanya walau sebentar tertutup."""

    def __init__(self):
        self.benda, self.koin, self.laju, self.t = [], [], LAJU, None

    def maju(self, t):
        if self.t is not None:
            for o in self.benda + self.koin:
                o["q"] -= o["laju"] * (t - self.t)
        self.t = t

    def _cocok(self, daftar, lihat, t, benda, c):
        baru, dekat = [], lambda o: 0.45 + 0.05 * o["q"] + 0.5 * (o["n"] == 1)
        for n in sorted(lihat, key=lambda n: n["q"]):
            calon = [o for o in daftar if o["t"] < t and abs(o["q"] - n["q"]) < dekat(o) and
                     (abs(o["v"] - n["v"]) < 0.17 if n["jenis"] == "koin" else min(o["v1"], n["v1"]) - max(o["v0"], n["v0"]) > 0.08)]
            if not calon:
                if n["q"] > 2.8:            # yang muncul tiba-tiba di dekat motor cuma tulisan atau panah
                    baru.append({**n, "laju": self.laju, "t": t, "n": 1, "awal": (t, n["q"]), "hilang": 0})
                continue
            o = min(calon, key=lambda o: abs(o["q"] - n["q"]) + 0.3 * (o["jenis"] != n["jenis"]))
            # Makin dekat makin jelas: jenis dan lebar terbaru yang dipakai.
            if o["jenis"] == n["jenis"] == "kendaraan" and o["n"] > 1:
                o["v0"], o["v1"] = 0.5 * (o["v0"] + n["v0"]), 0.5 * (o["v1"] + n["v1"])
            else:
                o.update({k: n[k] for k in ("v0", "v1", "v", "jenis") if k in n})
            o["q"] += 0.7 * (n["q"] - o["q"])
            o["t"], o["n"], o["hilang"] = t, o["n"] + 1, 0
            dt = t - o["awal"][0]
            if dt > 0.3:
                r = (o["awal"][1] - n["q"]) / dt
                if n["jenis"] == "kendaraan":
                    o["laju"] = min(7.0, max(0.5, r))
                elif 0.5 < r < 5.2 and o["n"] >= 5 and n["q"] < 5.5:
                    self.laju += 0.1 * (r - self.laju)
                if dt > 0.7:                # laju dihitung dari pengamatan yang belum lama
                    o["awal"] = (t - 0.35, n["q"] + r * 0.35)
            if n["jenis"] != "kendaraan":
                o["laju"] = self.laju
        for o in daftar:
            if o["t"] < t and 2.9 < o["q"] < 7:
                u = (o["v0"], o["v1"]) if "v0" in o else (o["v"], o["v"])
                # Tertutup kendaraan di depannya? Dihitung di kolom layar, karena kendaraannya tinggi.
                tutup = any(b["q"] + 0.2 < o["q"] < 3 * b["q"] and b["jenis"] == "kendaraan" and
                            (b["v0"] + c) / b["q"] < (u[1] + c) / o["q"] and (b["v1"] + c) / b["q"] > (u[0] + c) / o["q"]
                            for b in benda)
                o["hilang"] += 0.34 if tutup else 1
        habis = lambda o: 1.6 if o["jenis"] == "koin" else BELAKANG - PANJANG[o["jenis"]]
        return [o for o in daftar + baru if o["hilang"] < 3 and o["q"] > habis(o) and not (o["n"] == 1 and t - o["t"] > 0.2)]

    def isi(self, t, benda, koin, c=0.0):
        self.maju(t)
        self.koin = self._cocok(self.koin, [{"jenis": "koin", "v": v, "q": q} for v, q in koin], t, benda, c)
        # Koin yang masih jauh sempat dikira benda.
        self.benda = [o for o in self._cocok(self.benda, benda, t, benda, c) if not (
            o["jenis"] == "kendaraan" and o["t"] < t and o["v1"] - o["v0"] < 0.36 and
            any(abs(k["v"] - (o["v0"] + o["v1"]) / 2) < 0.18 and abs(k["q"] - o["q"]) < 0.9 for k in self.koin))]


LETAK = np.arange(-6, 7) * 0.105            # pilihan letak samping, satu langkah = 0,05 detik joystick penuh
LANGKAH = 0.105 / SAMPING


def rencana(p, jalur, awal, detik=1.9):
    """(jalan terbaik [(waktu, letak)], bahaya) mulai dari letak p, `awal` detik sesudah gambar diambil."""
    n = int(detik / LANGKAH)
    t = awal + np.arange(n + 1) * LANGKAH
    rugi = np.zeros((n + 1, len(LETAK)), np.float32)
    rugi += 0.001 * np.abs(LETAK)
    for o in jalur.benda:
        if o["n"] < 2 and o["q"] > 3.4:
            continue
        q = o["q"] - o["laju"] * t
        kena = (q < DEPAN) & (q + PANJANG[o["jenis"]] > BELAKANG)
        # Makin jauh waktunya makin belum pasti: jaga jarak waktu sedikit di depan.
        dekat = (q < DEPAN + 0.45) & (q + PANJANG[o["jenis"]] > BELAKANG - 0.25)
        sela = np.maximum(o["v0"] - LETAK, LETAK - o["v1"])         # negatif = di dalam benda
        berat = 60 if o["jenis"] == "rintangan" else 100
        rugi += np.outer(kena, berat * (sela < 0.12)) + np.outer(dekat, 0.25 * berat * (sela < 0.12) + 1.5 * (sela < 0.2))
    for o in jalur.koin:
        i = int(round((o["q"] - KOIN) / max(0.5, o["laju"]) / LANGKAH - awal / LANGKAH))
        if 0 <= i <= n and (o["n"] >= 2 or i < n // 2):
            jarak = np.abs(LETAK - o["v"])
            for s, b in ((-1, 0.25), (0, 0.5), (1, 0.25)):
                if 0 <= i + s <= n:
                    rugi[i + s] -= b * (12 * (jarak < 0.12) + 5 * ((jarak >= 0.12) & (jarak < 0.2)))
    m = len(LETAK)
    i0 = int(np.abs(LETAK - p).argmin())
    nilai = np.zeros((n + 1, m), np.float32)
    pilih = np.zeros((n + 1, m), np.int8)
    nilai[n] = rugi[n]
    for i in range(n - 1, -1, -1):
        k = np.full((3, m), 1e9, np.float32)
        geser = 0.05 + 0.004 * i            # lebih baik pindah lebih awal daripada mepet
        k[0] = nilai[i + 1]
        k[1, :-1] = nilai[i + 1][1:] + geser
        k[2, 1:] = nilai[i + 1][:-1] + geser
        pilih[i] = k.argmin(0)
        nilai[i] = rugi[i] + k.min(0)
    jalan, j = [(float(t[0]), float(LETAK[i0]))], i0
    for i in range(n):
        j += (0, 1, -1)[pilih[i, j]]
        jalan.append((float(t[i + 1]), float(LETAK[j])))
    # Bahaya: jalan terbaiknya pun tetap kena.
    bahaya = None
    for i, (_, v) in enumerate(jalan):
        r = float(rugi[i, int(np.abs(LETAK - v).argmin())])
        if r >= 20:
            bahaya = i * LANGKAH
            break
    return jalan, bahaya


class Setir:
    """Mendorong joystick selama waktu yang dihitung. Perintahnya dicatat untuk memperkirakan letak motor."""

    def __init__(self, hp, jam):
        self.hp, self.jam = hp, jam
        self.arah, self.rem, self.log = 0, False, []
        self.satu = hp.siap_jari() == "input"
        self._pewaktu, self._nomor, self._kunci = None, 0, threading.RLock()

    def _batal(self):
        if self._pewaktu:
            self._pewaktu.cancel()
            self._pewaktu = None

    def _kirim(self, arah):
        if arah == self.arah:
            return
        if arah and self.rem and self.satu:     # `input` cuma punya satu jari
            return
        x, y = GAGANG
        if self.arah == 0:
            self.hp.jari_turun(0, x, y, x + arah * JAUH, y)
        elif arah:
            self.hp.jari_geser(0, x + arah * JAUH, y)
        else:
            self.hp.jari_naik(0, x + self.arah * JAUH, y)
        self.arah = arah
        self.log.append((self.jam.time(), arah))
        del self.log[:-40]

    def belok(self, arah, detik=0.0):
        """Belok ke `arah` (-1, 0, 1) selama `detik`, lalu lurus lagi sendiri."""
        with self._kunci:
            self._batal()
            self._kirim(arah)
            self._nomor += 1
            if arah and detik:
                self._pewaktu = threading.Timer(detik, self._lurus, (self._nomor,))
                self._pewaktu.daemon = True
                self._pewaktu.start()

    def _lurus(self, nomor):
        with self._kunci:
            if nomor == self._nomor:
                self._kirim(0)

    def injak(self, ya):
        with self._kunci:
            if ya == self.rem:
                return
            if ya:
                if self.satu:
                    self.belok(0)
                self.hp.jari_turun(1, *REM)
            else:
                self.hp.jari_naik(1, *REM)
            self.rem = ya

    def lepas(self):
        self.injak(False)
        self.belok(0)

    def geseran(self, t0, t1, telat):
        """Perpindahan samping antara dua waktu menurut perintah yang sudah dikirim."""
        t0, t1, jumlah, arah, dulu = t0 - telat, t1 - telat, 0.0, 0, t0 - telat
        for t, baru in list(self.log):
            if t > t0:
                jumlah += arah * max(0.0, min(t, t1) - dulu)
                dulu = max(dulu, min(t, t1))
            arah = baru
        return SAMPING * (jumlah + arah * max(0.0, t1 - dulu))


class Ojek(Lomba):
    nama = "ojek"
    TELAT = 0.06                            # dari perintah sampai motornya bergerak

    def __init__(self, mesin):
        super().__init__(mesin)
        self.selesai = 0                    # perjalanan yang selesai sejak bensin terakhir terbaca

    def kenal(self, a):
        return self.m.bawaan.ada_judul(a, "ojek rem")

    @staticmethod
    def waktu(a):
        """Sisa waktu 0..1 dari batang oranye di atas."""
        r = a[102, 306:1826].astype(np.int16)
        return float(((r[:, 0] > 210) & (r[:, 1] > 120) & (r[:, 2] < 120)).sum()) / 1520

    def pilih_analog(self, a):
        """Kalau cara menyetirnya "Geser", ganti ke Analog: itu yang dipakai bot. True kalau ditekan."""
        warna = lambda x: a[392:398, x - 60:x - 50].astype(int).mean((0, 1)) @ (1, 1, -1)
        if warna(1163) > 340 and warna(1404) < 150:
            self.m.hp.ketuk(1404, 409)
            return True
        return False

    @staticmethod
    def berjalan(a):
        """Tombol jeda putih di kanan atas masih terang. Dipakai kalau tuas remnya sedang berubah bentuk."""
        g = a[64:90, (2207, 2231)].min()
        sela = a[64:90, 2217:2221].astype(int).mean((0, 1))
        return bool(g > 200 and sela.max() < 110 and sela[2] > sela[0])

    def kerja(self, a):
        m, jam = self.m, self.m.jam
        m.status = "ngojol"
        m.iklan.kenal_game()
        setir, jalur, aspal = Setir(m.hp, jam), Jalur(), []
        p, c_lama, t_lama, mulai, hilang, ditekan = 0.0, None, None, None, 0, 0.0
        beda_kamera, self.jejak, self.melawan = 0, [], 0
        gambar = 0
        try:
            while m.jalan:
                a = m._frame(kembar=True)
                if a is None or not (self.kenal(a) or mulai and self.berjalan(a)):
                    hilang += 1
                    setir.lepas()
                    if hilang >= 3:
                        break
                    continue
                kini = jam.time()
                hilang, m.terakhir, gambar = 0, a, gambar + 1
                t = min(kini, m.hp.saat_gambar + 0.02)
                sisa = self.waktu(a)
                if mulai is None:
                    if sisa > 0.994:        # masih hitung mundur
                        if kini - ditekan > 1 and self.pilih_analog(a):
                            ditekan = kini
                        jam.sleep(0.04)
                        continue
                    mulai, gambar = kini, 0
                    m.catat("ngojol: jalan")
                c, nilai = geseran(a)
                if nilai < 45:              # layarnya tertutup sesuatu
                    setir.lepas()
                    continue
                if t_lama is not None:
                    p += setir.geseran(t_lama, t, self.TELAT)
                p = min(0.68, max(-0.68, p))
                terlihat = letak_motor(a, c, p)
                if terlihat is not None:
                    p += 0.5 * (terlihat - p)
                if c_lama is not None and t > t_lama + 0.02:
                    # Kamera selalu menyusul motor, jadi letak motor juga ketahuan dari gerak kameranya.
                    k = min(0.7, max(-0.7, -((c - c_lama) / (t - t_lama) / KAMERA + c) / IKUT))
                    beda_kamera = beda_kamera + 1 if abs(k - p) > 0.3 else 0
                    if beda_kamera >= 3:
                        p, beda_kamera = k, 0
                    self._periksa_jari(setir, t, k)
                c_lama, t_lama = c, t
                benda, koin = lihat(a, c, p, aspal)
                if kini - mulai < 0.9:      # tulisan "MULAI!" melintang di jalan, mirip kendaraan
                    benda = [o for o in benda if o["jenis"] == "rintangan"]
                jalur.isi(t, benda, koin, c)
                self._setir(setir, jalur, p, t, sisa)
        finally:
            setir.lepas()
            m.hp.layar_selesai()
        if mulai is not None and jam.time() - mulai > 5:
            lama = jam.time() - mulai
            self.selesai += 1
            m.catat(f"ngojol selesai dalam {lama:.0f} detik ({gambar / lama:.0f} gambar per detik, sentuhan {m.hp.siap_jari()})")

    def _setir(self, setir, jalur, p, t, sisa):
        awal = self.m.jam.time() - t + self.TELAT
        kini = min(0.66, max(-0.66, p + setir.geseran(t, t + awal, self.TELAT)))
        jalan, bahaya = rencana(kini, jalur, awal)
        # Rem hanya kalau memang tidak ada celah dan waktunya masih banyak.
        rem = bahaya is not None and bahaya < 0.9 and sisa > 0.12
        setir.injak(rem)
        v = [q for _, q in jalan]
        beda = np.diff(v)
        arah = 1 if beda[0] > 1e-6 else -1 if beda[0] < -1e-6 else 0
        i = 0
        while arah and i < len(beda) and beda[i] * arah > 1e-6:
            i += 1
        jauh = (v[i] - kini) * arah
        setir.belok(arah if jauh > 0.05 else 0, max(0.0, jauh) / SAMPING)

    def _periksa_jari(self, setir, t, k):
        """Sudah belok beberapa kali tapi motornya tidak ikut bergeser: cara menyentuhnya diganti."""
        if self.jejak is None:
            return
        self.jejak = [j for j in self.jejak if t - j[0] < 0.75] + [(t, k)]
        t0, k0 = self.jejak[0]
        d = setir.geseran(t0, t, self.TELAT)
        if t - t0 < 0.35 or abs(d) < 0.4:
            return
        self.jejak = [(t, k)]
        if (k - k0) / d > 0.35:
            self.melawan -= 1
            if self.melawan <= -3:
                self.jejak = None           # menurut
            return
        self.melawan += 1
        if self.melawan >= 3:
            self.melawan = 0
            setir.lepas()
            setir.satu = self.m.hp.ganti_jari() == "input"
            self.m.catat("ngojol: motornya tidak menurut, ganti cara menyentuh")
            if setir.satu:
                self.jejak = None


def rupiah(n):
    return f"Rp{n:,}".replace(",", ".") if n else "tidak terbaca"


class OjekHP:
    """Aplikasi OjekKampung di HP: terima order di malam hari, dan isi bensin kalau tangkinya kosong."""
    nama = "aplikasi ojek"
    KIRI, KANAN = 940, 1445
    IKON_HP, BERANDA, TUTUP = (2190, 700), (1200, 997), (1370, 997)
    BUKA, SELESAI = 17 * 60, 21 * 60 + 20   # jam narik di game 17.00 sampai 21.30
    ENERGI = 11                             # energi yang terpakai tiap order
    DIAM = 5                                # detik Pak Misran berdiri diam sebelum HP-nya dibuka

    def __init__(self, mesin):
        self.m = mesin
        self.sisa = None                    # isi tangki yang terakhir terbaca
        self.lagi, self.gagal, self.digulung = 0.0, 0, None
        self.habis = False                  # tanggal game saat ordernya sudah habis (False = belum)
        self.tunda, self.dibuka, self.gagal_terima = 0.0, False, 0
        self.terlihat = self.diterima = -1e9
        self.hari_daftar = False
        self._mulai_cari(True)
        self.diam = None                    # (gambar kecil, sejak kapan tidak berubah)

    # ---------- terima order ----------
    def boleh(self):
        """Terima order sendiri? Hanya sesudah keluar warung, dan energinya masih cukup."""
        m = self.m
        e = m.energi.akhir
        return m.cfg["terima_ojek"] and m.cfg["sampingan"] and "ojek" not in m.cfg["game_mati"] and m.tempat == "luar" and \
            m.jam.time() >= self.tunda and (e is None or e >= m.cfg["energi_min_kerja"])

    def tombol_terima(self, a):
        """Titik semua tombol biru "Terima order" yang terlihat utuh, dari atas ke bawah."""
        r = a[200:945].astype(np.int16)
        biru = (r[..., 2] > 200) & (r[..., 0] < 80) & (r[..., 1] > 90) & (r[..., 1] < 160)
        ujung = (biru[:, 968:1000].mean(1) > 0.8) & (biru[:, 1390:1420].mean(1) > 0.8)
        # Di atasnya kartu putih; kartu pengemudi yang juga biru tidak begitu.
        return [(1200, 200 + int(y0 + y1) // 2) for y0, y1 in runtun(ujung)
                if 56 <= y1 - y0 <= 84 and y0 > 14 and (r[y0 - 14:y0 - 7, 980:1420].min(2) > 200).mean() > 0.8]

    def harga(self, a, tombol):
        """[(harga, y)] kartu yang harganya terlihat, dari atas. Harga 0 = kartunya jelas ada tapi tidak terbaca."""
        r = a[200:945, 1270:1452].astype(np.int16)
        biru = (r[..., 2] - r[..., 0] > 90) & (r[..., 0] < 120) & (r[..., 2] > 120) & (r[..., 1] < 130)
        putih = (a[200:945, 1225:1250].min(2) > 215).mean(1)            # kartunya, di kiri harga
        hasil = []
        for y0, y1 in runtun(biru[:, 60:].sum(1) > 2):
            if 12 <= y1 - y0 <= 32 and putih[y0:y1].mean() > 0.7 and y0 >= 24 and y1 + 14 <= len(r):
                h, y = self._angka_harga(255.0 - r[max(0, y1 - 34):y1 + 14, :, 0]), 200 + int(y0 + y1) // 2
                if h or self._tombolnya(y, tombol):
                    hasil.append((h, y))
        return hasil

    @staticmethod
    def _tombolnya(y, tombol):
        """Tombol milik kartu yang harganya di baris y, atau None."""
        return next((t for t in tombol if 250 < t[1] - y < 520), None)

    def _angka_harga(self, g):
        """Baca "Rp21.000" (rata kanan) dari gambar gelap-terang g; 0 kalau meragukan."""
        t = self.m.bawaan.harga
        nama = list(t)                      # "0".."9", lalu huruf p dari "Rp"
        T = np.stack([v[:, :20].ravel() for v in t.values()])
        T = T - T.mean(1, keepdims=True)
        T /= np.linalg.norm(T, axis=1, keepdims=True)

        def mirip_huruf(x, y):
            k = g[y:y + 34, max(0, round(x)):round(x) + 20]
            if k.shape != (34, 20) or k.std() < 12:
                return np.zeros(len(nama))
            k = k.ravel() - k.mean()
            return T @ k / np.linalg.norm(k)
        angka = [i for i, c in enumerate(nama) if c != "p"]
        # Letak tepatnya dicari dari tiga angka terakhir.
        n, x, y = max((sum(mirip_huruf(x + 19.8 * i, y)[angka].max() for i in range(3)), x, y)
                      for x in range(104, 113) for y in range(0, g.shape[0] - 33))
        if n < 3 * 0.6:
            return 0
        s = "".join(nama[angka[int(mirip_huruf(x + 19.8 * i, y)[angka].argmax())]] for i in range(3))
        x -= 9
        for _ in range(3):
            x -= 19.8
            v = max((mirip_huruf(x + d, y) for d in (-1, 0, 1)), key=lambda v: v.max())
            satu, dua = np.argsort(v)[:-3:-1]
            if nama[satu] == "p":
                break
            if v[satu] < 0.6 or v[satu] - v[dua] < 0.04:
                return 0
            s = nama[satu] + s
        return int(s) if len(s) > 3 else 0

    def ikon(self, a):
        """Titik ikon OjekKampung di layar depan HP, atau None."""
        r = a[290:945:4, 930:1470:4].astype(np.int16)
        t = self.m.bawaan.judul_["ikon ojek"][2]
        h, w = t.shape
        for x, y, p in potongan((r[..., 2] > 170) & (r[..., 0] < 100) & (r[..., 1] < 175) & (r[..., 2] - r[..., 0] > 100)):
            if 14 <= p.shape[0] <= 30 and 14 <= p.shape[1] <= 30:
                cx, cy = 930 + x * 4 + p.shape[1] * 2, 290 + y * 4 + p.shape[0] * 2
                area = abu(a[cy - h // 2 - 10:cy + h // 2 + 10, cx - w // 2 - 10:cx + w // 2 + 10])
                if cari_teks(area, t) > 0.75:
                    return cx, cy
        return None

    def cek_ditutup(self):
        """Pemain menutup sendiri aplikasi ojeknya: jangan direbut."""
        kini = self.m.jam.time()
        if self.boleh() and not self.nihil and kini - self.terlihat < 20 and self.terlihat > self.diterima:
            self.terlihat, self.tunda = -1e9, kini + 600
            self.m.catat("aplikasi ojek ditutup, terima order berhenti dulu 10 menit")

    def buka(self, a):
        """Dipanggil selagi di luar warung. True kalau HP-nya dibuka untuk narik ojek."""
        m, kini = self.m, self.m.jam.time()
        kecil = abu(a[400:800:8, 800:1700:8])
        if self.diam is None or np.median(np.abs(kecil - self.diam[0])) > 3:
            self.diam = (kecil, kini)
        if not self.boleh() or kini - self.diam[1] < self.DIAM or kini - self.diterima < 20 or \
                (self.habis is not False and self.habis is m.harian.hari):
            return False
        jam = m.harian.jam(a)
        if jam is None or not self.BUKA <= jam <= self.SELESAI:
            return False
        m.catat("sudah di luar warung dan jam narik, buka OjekKampung")
        self.diam = None
        m.hp.ketuk(*self.IKON_HP)
        tunggu, b = m.belanja._tunggu, m.bawaan
        a = tunggu(lambda a: b.ada_judul(a, "tutup hp"), 4)
        for n in range(4):
            if a is None:
                break
            m.jam.sleep(0.5)                # HP-nya masih bergerak
            a = m._frame()
            if a is None or self.kenal(a):
                break
            titik = self.ikon(a)
            if titik:
                m.hp.ketuk(*titik)
                a = tunggu(self.kenal, 4)
                break
            if n == 0:
                m.hp.ketuk(*self.BERANDA)
            else:
                m.hp.seret(1200, 780, 1200, 460, 400)
            m.jam.sleep(0.4)
            a = m._frame()
        if a is not None and self.kenal(a):
            self.dibuka, self.terlihat = True, m.jam.time()
            self._mulai_cari(True)
            return True
        m.catat("OjekKampung tidak ketemu di HP, dicoba lagi 15 menit lagi")
        self.tunda = m.jam.time() + 900
        self._tutup()
        return True

    def _tutup(self):
        m = self.m
        self.dibuka, self.terlihat = False, -1e9
        for _ in range(4):
            a = m._frame()
            if a is None or not m.bawaan.ada_judul(a, "tutup hp"):
                return
            m.hp.ketuk(*self.TUTUP)
            m.jam.sleep(0.8)

    def terima(self, a):
        """Terima order yang paling mahal: sekali gulung untuk melihat semua harga, lalu cari yang tertinggi."""
        m = self.m
        m.status = "ojek: mencari order termahal"
        kecil = abu(a[210:940:10, 960:1430:10])
        m.jam.sleep(0.2)
        a = m._frame()
        if a is None or not self.kenal(a) or np.abs(abu(a[210:940:10, 960:1430:10]) - kecil).mean() > 1.5:
            return                          # masih bergulir
        tombol = self.tombol_terima(a)
        kartu = self.harga(a, tombol)
        self._urutkan(kartu)
        if self.turun >= 70 and tombol:     # daftarnya tidak masuk akal: jangan berputar-putar terus
            return self._ambil(tombol[0], 0)
        if self.daftar:
            dicari = max(self.daftar)
            for h, y in sorted(kartu, reverse=True):
                if h < dicari:
                    break
                if self._tombolnya(y, tombol):
                    return self._ambil(self._tombolnya(y, tombol), h)
                if y > 440:                 # tombolnya masih di bawah layar: naikkan kartunya
                    return self._gulung(min(300, round((y - 340) / 1.25)), 900)
            # Letaknya di daftar sudah diketahui: langsung ke arah sana.
            sini = [self.daftar.index(h) for h, _ in kartu if self.daftar.count(h) == 1]
            if sini and not self.penuh and self.turun == 0:
                self.arah = 1 if self.daftar.index(dicari) > sini[0] else -1
        mentok = self.layar_lama is not None and np.abs(kecil - self.layar_lama).mean() < 2
        if not mentok:
            self.layar_lama = kecil
            return self._gulung(260 * self.arah, 500)
        # Sampai di ujung daftar. Satu lintasan penuh berarti semua harga sudah terlihat.
        if self.penuh:
            self.daftar = self.dilihat[::self.arah]
            if not self.daftar:
                self.nihil = True
                if self.dibuka:
                    self.habis = m.harian.hari
                    m.catat("order ojek malam ini sudah habis")
                    self._tutup()
                return
            m.catat("harga order ojek: " + ", ".join(rupiah(h) for h in sorted(self.daftar, reverse=True)))
        self.arah, self.penuh, self.layar_lama = -self.arah, True, None
        self.dilihat, self.kartu_lama = [], []
        self._urutkan(kartu)

    def _urutkan(self, kartu):
        """Catat kartu yang baru muncul. Kartu lama cuma bisa bergeser melawan arah gulungan."""
        lama = list(self.kartu_lama)
        for h, y in kartu[::self.arah]:
            sama = [k for k in lama if k[0] == h and (k[1] - y) * self.arah > -8]
            if sama:
                lama.remove(sama[0])
            else:
                self.dilihat.append(h)
        self.kartu_lama = kartu

    def _gulung(self, jauh, ms):
        self.turun += 1
        tengah = 660
        self.m.hp.seret(1200, tengah + jauh // 2, 1200, tengah - jauh // 2, ms)
        self.m.jam.sleep(0.4)

    def _ambil(self, titik, harga):
        m = self.m
        m.hp.ketuk(*titik)
        if m.belanja._tunggu(lambda a: not self.kenal(a), 4) is None:
            self.gagal_terima += 1
            if self.gagal_terima >= 3:
                self.gagal_terima, self.tunda = 0, m.jam.time() + 600
                m.catat("order ojek tidak mau diterima, cek HP. Dicoba lagi 10 menit lagi", True)
                if self.dibuka:
                    self._tutup()
            self.sisa = self.digulung = None        # mungkin bensinnya habis: lihat lagi kartunya
            return
        self.diterima, self.gagal_terima, self.dibuka = m.jam.time(), 0, True
        if self.daftar and harga in self.daftar:
            self.daftar.remove(harga)
        if m.energi.akhir is not None:
            m.energi.akhir = max(0, m.energi.akhir - self.ENERGI)
        m.catat("ojek: order diterima" + (", " + rupiah(harga) if harga else ""))
        m.jam.sleep(0.5)

    def _mulai_cari(self, lupa=False):
        """Aplikasinya baru terbuka. Harga tertinggi yang sudah diketahui tetap dipakai malam itu."""
        if lupa or self.hari_daftar is not self.m.harian.hari:
            self.daftar, self.hari_daftar = None, self.m.harian.hari
        self.turun, self.buntu, self.nihil, self.layar_lama = 0, 0, False, None
        # Belum tahu harganya: ke atas dulu, supaya lintasan ke bawahnya penuh.
        self.arah, self.penuh, self.dilihat, self.kartu_lama = 1 if self.daftar else -1, False, [], []

    def kenal(self, a):
        return self.m.bawaan.ada_judul(a, "ojekkampung")

    def bensin(self, a):
        """(isi 0..10, tombol beli atau None), atau None kalau kartunya tidak terlihat."""
        r = a[200:900, 948:1442].astype(np.int16)
        rentang = r.max(2) - r.min(2)
        wadah = (r.max(2) < 140) & (r[..., 2] - r[..., 0] > 15)             # batang kosongnya biru gelap
        ruas = (rentang > 90) & (r[..., 2] < r.max(2) - 15)                 # hijau, kuning, atau merah
        biru = (r[..., 2] > 180) & (r[..., 2] - r[..., 0] > 110) & (r[..., 1] < 165)
        for y0, y1 in runtun((wadah | ruas)[:, 22:-22].mean(1) > 0.6):
            if not 28 <= y1 - y0 <= 60 or y0 < 14 or biru[max(0, y0 - 14):y0 - 4, 22:-22].mean() < 0.4:
                continue
            c = (y0 + y1) // 2
            isi = [k for k in runtun(ruas[c - 3:c + 4].mean(0) > 0.6) if k[1] - k[0] >= 18]
            if any(k[1] - k[0] > 60 for k in isi):      # itu tombol kuningnya
                continue
            y = 200 + y1
            tombol = next((((q[0] + q[2]) // 2, (q[1] + q[3]) // 2) for q in self.m.bawaan.kotak_kuning(a)
                           if self.KIRI < q[0] and q[2] < self.KANAN and q[2] - q[0] > 380 and 0 < q[1] - y < 60), None)
            return len(isi), tombol
        return None

    def kerja(self, a):
        m, kini = self.m, self.m.jam.time()
        if kini - self.terlihat > 6 or self.diterima > self.terlihat:       # aplikasinya baru terbuka
            self._mulai_cari(self.diterima <= self.terlihat)
        self.terlihat = kini
        otomatis = self.boleh() and not self.nihil
        m.status = "aplikasi ojek: kamu yang pilih order" if m.cfg["terima_ojek"] is False or m.tempat == "luar" else \
            "aplikasi ojek: order diterima sendiri kalau sudah di luar warung"
        b = self.bensin(a)
        if b:
            if self.sisa != b[0]:
                m.catat(f"bensin ojek cukup untuk {b[0]} order")
            self.sisa, m.ojek.selesai, self.digulung = b[0], 0, None
            if b[0] == 0 and b[1] and m.cfg["isi_bensin"] and kini >= self.lagi:
                return self.beli(b[1])
        kosong = self.sisa is not None and self.sisa - m.ojek.selesai <= 0
        # Kartu bensinnya tergulung ke atas: dilihat sekali kalau belum pernah terbaca atau menurut hitungan sudah habis.
        perlu = kosong and (m.cfg["isi_bensin"] or otomatis) or otomatis and self.sisa is None
        if b is None and perlu and self.digulung != (self.sisa, m.ojek.selesai):
            self.digulung = self.sisa, m.ojek.selesai
            for _ in range(14):             # daftarnya bisa panjang: sampai kartunya kelihatan
                m.hp.seret(1200, 380, 1200, 820, 250)
                m.jam.sleep(0.3)
                a = m._frame()
                if a is None or not self.kenal(a) or self.bensin(a):
                    break
            m.jam.sleep(0.5)
            return
        self.buntu = self.buntu + 1 if kosong else 0
        # Sudah digulung tapi bensinnya tetap tidak terbaca (kartunya abu-abu kalau ordernya habis): daftarnya yang menentukan.
        if otomatis and (not kosong or b is None and self.buntu > 4):
            return self.terima(a)
        if otomatis and self.dibuka and self.buntu >= 10:       # HP dibuka bot: jangan dibiarkan terbuka terus
            m.catat("bensin ojek kosong dan belum terisi, terima order dicoba lagi 15 menit lagi", True)
            self.buntu, self.nihil, self.digulung, self.tunda = 0, True, None, kini + 900
            return self._tutup()
        if self.dibuka and self.nihil is False and not otomatis and kini >= self.tunda and m.cfg["terima_ojek"] and m.tempat == "luar":
            m.catat("energi tinggal sedikit, ojek berhenti dulu")
            self.nihil = True
            return self._tutup()
        m.jam.sleep(0.4)

    def beli(self, titik):
        m = self.m
        m.jam.sleep(0.4)
        a = m._frame()
        b = self.bensin(a) if a is not None and self.kenal(a) else None
        if not b or b[0] != 0 or not b[1]:  # dibaca dua kali, supaya tidak membeli selagi masih ada isinya
            return
        m.catat("bensin ojek habis, isi penuh", True)
        m.hp.ketuk(*b[1])
        ya = lambda a: next((((q[0] + q[2]) // 2, (q[1] + q[3]) // 2) for q in m.bawaan.kotak_kuning(a)
                             if 1200 < q[0] and q[2] < 1610 and 570 < q[1] < q[3] < 700), None)
        a = m.belanja._tunggu(lambda a: not self.kenal(a) and ya(a), 3)
        if a is not None:
            m.hp.ketuk(*ya(a))
            a = m.belanja._tunggu(lambda a: self.kenal(a) and (self.bensin(a) or (0,))[0] > 0, 4)
        if a is None:
            self.gagal += 1
            self.lagi = m.jam.time() + 60 * self.gagal
            m.catat("bensin belum terisi, cek HP (uangnya kurang?)", True)
        else:
            self.gagal, self.sisa = 0, self.bensin(a)[0]
            m.catat(f"bensin terisi, cukup untuk {self.sisa} order")
