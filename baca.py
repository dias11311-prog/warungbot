"""Membaca layar game: kertas PESANAN dan rak barang. Hanya butuh numpy.

Semua koordinat dalam ukuran layar 2400x1080. Kalau game mengubah tata letak,
yang perlu diubah cukup blok TATA LETAK di bawah.
"""
import os
import re

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

# ---------- TATA LETAK ----------
LEBAR, TINGGI = 2400, 1080
SUDUT = 2.86                      # kemiringan kertas pesanan (derajat)
POROS = (1200, 275)
AREA_KERTAS = (850, 150, 1550, 800)
KUNING = (255, 236, 130)
TINGGI_JUDUL = 66                 # dari tepi atas kertas sampai garis pertama
KIRI_NAMA = 76                    # nama mulai setelah ikon
LEBAR_JUMLAH = 74                 # sisi kanan tempat "0/2", untuk menemukan baris
LEBAR_DUA_KOLOM = 440             # kertas selebar ini mungkin berisi dua kolom
CELAH_JUMLAH = 10                 # jarak maksimum antar angka ("11" cukup renggang)
# (panel, x tengah tiap kolom, y tengah tulisan nama tiap baris, jarak ikon di atas nama)
RAK = [
    ("dapur", (238, 418, 598, 779), (355, 496, 637, 777), 68),
    ("camilan", (1620, 1801, 1981, 2161), (355, 496, 637, 777), 68),
    ("pulsa", (368, 512, 656, 799, 939), (981,), 50),
]
PUTIH_AKTIF = 195                 # barang terkunci tulisannya redup (puncak ~145)
AMBANG_HURUF = (0.95, 0.86, 0.77, 0.68)  # dicoba bergantian, diambil yang paling cocok
COCOK_NAMA = 0.70
COCOK_LABEL = 0.62
# --------------------------------

H = 24


def kotak(m):
    ys, xs = np.where(m.any(1))[0], np.where(m.any(0))[0]
    if len(ys) == 0:
        return None
    return m[ys[0]:ys[-1] + 1, xs[0]:xs[-1] + 1]


def ubah_ukuran(a, h, w):
    """Rata-rata area, supaya hasil mengecilkan gambar tetap halus."""
    a = np.asarray(a, np.float32)
    n = 3
    y = ((np.arange(h * n) + 0.5) * a.shape[0] / (h * n)).astype(int)
    x = ((np.arange(w * n) + 0.5) * a.shape[1] / (w * n)).astype(int)
    return a[y][:, x].reshape(h, n, w, n).mean((1, 3))


def mirip(a, b):
    a, b = a - a.mean(), b - b.mean()
    d = float(np.sqrt((a * a).sum() * (b * b).sum()))
    return float((a * b).sum()) / d if d else 0.0


def potongan(m):
    """Komponen tersambung (8 arah), urut dari kiri. Mengembalikan (x, y, masker).

    Dikerjakan per deretan piksel, bukan per piksel: di HP ini bagian yang paling sering dipakai untuk membaca tulisan.
    """
    t, l = m.shape
    tepi = np.zeros((t, l + 2), np.int8)
    tepi[:, 1:-1] = m
    tepi = np.diff(tepi, axis=1)
    ys, awal = np.nonzero(tepi == 1)
    akhir = np.nonzero(tepi == -1)[1]
    ys, awal, akhir = ys.tolist(), awal.tolist(), akhir.tolist()
    induk = list(range(len(ys)))

    def akar(i):
        while induk[i] != i:
            induk[i] = induk[induk[i]]
            i = induk[i]
        return i

    atas = 0                                # deretan di baris sebelumnya yang masih mungkin bersentuhan
    for i, y in enumerate(ys):
        while atas < i and (ys[atas] < y - 1 or ys[atas] == y - 1 and akhir[atas] < awal[i]):
            atas += 1
        k = atas
        while k < i and ys[k] == y - 1 and awal[k] <= akhir[i]:
            a, b = akar(k), akar(i)
            if a != b:
                induk[max(a, b)] = min(a, b)
            k += 1
    kelompok = {}
    for i in range(len(ys)):
        kelompok.setdefault(akar(i), []).append(i)
    hasil = []
    for d in kelompok.values():
        x0, x1, y0 = min(awal[i] for i in d), max(akhir[i] for i in d), ys[d[0]]
        k = np.zeros((ys[d[-1]] - y0 + 1, x1 - x0), bool)
        for i in d:
            k[ys[i] - y0, awal[i] - x0:akhir[i] - x0] = True
        hasil.append((x0, next(ys[i] for i in d if awal[i] == x0), y0, k))
    hasil.sort(key=lambda h: h[:2])
    return [(x, y, k) for x, _, y, k in hasil]


class Pembaca:
    def __init__(self, berkas=None):
        berkas = berkas or os.path.join(os.path.dirname(os.path.abspath(__file__)), "template.npz")
        self.nama, self.angka, self.label = [], [], {}
        self._ingat_sel = {}
        with np.load(berkas) as d:
            for kunci in d.files:
                jenis, _, teks = kunci.split("|")
                a = d[kunci].astype(np.float32)
                if jenis == "label":
                    self.label.setdefault(teks, []).append(a / 15)
                else:
                    getattr(self, jenis).append((teks.replace("%", "/"), *a.shape, a))
        x0, y0, x1, y1 = AREA_KERTAS
        a = np.deg2rad(SUDUT)
        xx, yy = np.meshgrid(np.arange(x0, x1) - POROS[0], np.arange(y0, y1) - POROS[1])
        sy = -xx * np.sin(a) + yy * np.cos(a) + POROS[1]
        # Kertas miring naik ke kanan: y sumber turun saat x bertambah.
        sx = xx * np.cos(a) + yy * np.sin(a) + POROS[0]
        self._ix, self._iy = sx.astype(int), sy.astype(int)
        self._fx = (sx - self._ix)[..., None].astype(np.float32)
        self._fy = (sy - self._iy)[..., None].astype(np.float32)

    def _tegakkan(self, layar, b=slice(None), k=slice(None)):
        ix, iy, fx, fy = self._ix[b, k], self._iy[b, k], self._fx[b, k], self._fy[b, k]
        g = lambda j, i: layar[j, i].astype(np.float32)
        return (g(iy, ix) * (1 - fx) + g(iy, ix + 1) * fx) * (1 - fy) + \
               (g(iy + 1, ix) * (1 - fx) + g(iy + 1, ix + 1) * fx) * fy

    @staticmethod
    def _paling_mirip(m, daftar, toleransi):
        m = kotak(m)
        if m is None or m.shape[0] < 6:
            return None, 0.0, 0.0
        rasio = m.shape[1] / m.shape[0]
        skor, kecil = {}, {}
        for teks, h, w, t in daftar:
            if abs(np.log(rasio * h / w)) > toleransi:
                continue
            if (h, w) not in kecil:
                kecil[h, w] = ubah_ukuran(m, h, w)
            skor[teks] = max(skor.get(teks, -1), mirip(kecil[h, w], t))
        if not skor:
            return None, 0.0, 0.0
        urut = sorted(skor.items(), key=lambda s: -s[1])
        return urut[0][0], urut[0][1], urut[0][1] - (urut[1][1] if len(urut) > 1 else 0)

    def baca_nama(self, m):
        teks, skor, selisih = self._paling_mirip(m, self.nama, 0.13)
        return teks if skor >= COCOK_NAMA and selisih >= 0.04 else None

    def baca_jumlah(self, m, lengkap=False):
        """'1/3' -> (1, 3). None kalau tidak terbaca. lengkap: tulisan hijau, berarti n/n."""
        s = ""
        for _, _, k in potongan(m):
            if k.sum() < 12:
                continue
            c, skor, _ = self._paling_mirip(k, self.angka, 0.45)
            s += c if skor >= 0.6 else "?"
        if lengkap:
            r = re.search(r"/(\d{1,2})$", s)
            return (int(r[1]), int(r[1])) if r and int(r[1]) else None
        r = re.fullmatch(r"(\d{1,2})/(\d{1,2})", s)
        if not r:
            return None
        ada, minta = int(r[1]), int(r[2])
        return (ada, minta) if 0 < minta and ada <= minta else None

    def pesanan(self, layar):
        """None = kertas tidak ada; [] = menunggu pembeli; selain itu daftar baris."""
        # Cari letak kertas secara kasar dulu, baru bagian itu saja yang dibaca teliti.
        kasar = layar[self._iy[::4, ::4], self._ix[::4, ::4]].astype(np.int16)
        kasar = np.abs(kasar - np.array(KUNING, np.int16)).sum(2) < 60
        ys = np.where(kasar.sum(1) > 18)[0]
        if len(ys) < 8 or ys[0] > 17:
            return None
        putus = np.where(np.diff(ys) > 6)[0]
        y1 = ys[putus[0]] if len(putus) else ys[-1]
        xs = np.where(kasar[ys[0]:y1 + 1].mean(0) > 0.12)[0]
        if len(xs) < 20:
            return None
        k0 = max(0, xs[0] * 4 - 16)
        g = self._tegakkan(layar, slice(0, y1 * 4 + 24), slice(k0, xs[-1] * 4 + 20))
        beda = np.abs(g - np.array(KUNING, np.float32)).sum(2)
        kuning = beda < 50
        # Sore hari dinding dan papan warung di belakang kertas ikut kekuningan, jadi tepi kertas dicari
        # dengan warna kertasnya sendiri, bukan sekadar "mirip kuning".
        tengah = POROS[0] - AREA_KERTAS[0] - k0
        contoh = np.zeros_like(kuning)
        contoh[8:80, max(0, tengah - 90):tengah + 90] = True
        contoh &= kuning
        if contoh.sum() < 800:
            return None
        kuning = np.abs(g - np.median(g[contoh], 0)).max(2) < 18
        baris = np.where(kuning.sum(1) > 90)[0]
        if len(baris) < 40:
            return None
        putus = np.where(np.diff(baris) > 18)[0]
        atas, bawah = baris[0], baris[putus[0]] if len(putus) else baris[-1]
        if atas > 60 or bawah - atas < 40:
            return None
        rata = kuning[atas:bawah + 1].mean(0)
        jelas = lambda p: sum(bool(b["nama"] and (b["jumlah"] or b["lengkap"])) for b in p)
        hasil = lebar = None
        # Ambang rendah tahan ikon besar, ambang tinggi tahan latar yang sewarna kertas.
        for ambang in (0.12, 0.25):
            isi = rata > ambang
            kiri = kanan = tengah
            # Ikon/tulisan bisa menutup beberapa kolom, jadi celah kecil dilompati.
            while kiri > 6 and isi[kiri - 6:kiri].any():
                kiri -= 1
            while kanan < len(isi) - 6 and isi[kanan + 1:kanan + 7].any():
                kanan += 1
            if kanan - kiri < 200 or (kiri, kanan) == lebar:
                continue
            lebar = kiri, kanan
            p = self._isi_kertas(g[atas:bawah - 3, kiri:kanan + 1], beda[atas:bawah - 3, kiri:kanan + 1], jelas)
            if hasil is None or jelas(p) > jelas(hasil):
                hasil = p
            if jelas(hasil) == len(hasil):
                break
        return hasil

    def _isi_kertas(self, g, beda, jelas):
        """Baris pesanan dari kertas yang tepinya sudah ketemu."""
        if beda.shape[0] < 95:
            return []                       # kertas pendek: "Menunggu pembeli..."
        hijau = (g[..., 1] - g[..., 0] > 15) & (beda > 120)
        # HABIS merah tua (208, 56, 35), angka biasa jingga (197, 103, 35).
        merah = (g[..., 0] > 150) & (g[..., 1] < 85) & (g[..., 0] - g[..., 1] > 110)
        satu = self._satu_kolom(beda, hijau, merah) or [
            {"nama": None, "gambar": None, "jumlah": None, "lengkap": False}]
        if beda.shape[1] < LEBAR_DUA_KOLOM:
            return satu
        # Kertas lebar selalu dicoba dua-duanya: kalau kolom kiri sudah hijau semua, bacaan satu kolom tampak beres.
        dua = self._dua_kolom(g, beda)
        return dua if jelas(dua) > jelas(satu) else satu

    def _dua_kolom(self, warna, beda):
        """Pesanan banyak barang: dua kolom. Jumlahnya bisa di bawah nama, bisa di kanannya.

        Tiap sel dibatasi garis tipis; nama dan jumlah dibedakan dari warnanya, bukan dari letaknya.
        """
        t, l = beda.shape
        garis = np.where(((beda > 22) & (beda < 160)).mean(1) > 0.45)[0]
        garis = [int(q[0]) for q in np.split(garis, np.where(np.diff(garis) > 4)[0] + 1) if len(q)]
        garis = [y for y in garis if y >= TINGGI_JUDUL - 12]
        if not garis:
            return []
        batas = garis + ([t] if t - garis[-1] > 40 else [])
        r, h = warna[..., 0], warna[..., 1]
        hijau = (h - r > 15) & (beda > 120)
        jingga = (r - h > 45) & (r > 130) & (beda > 90)
        merah = (r > 150) & (h < 85) & (r - h > 110)
        kiri, kanan = [], []
        # Jarak ikon ke tulisan beda-beda antar kertas: diukur, bukan dihafal.
        awal = self._awal_tulisan(beda, 52, 92, KIRI_NAMA), self._awal_tulisan(beda, l // 2 + 40, l // 2 + 82, l // 2 + 66)
        for y0, y1 in zip(batas, batas[1:]):
            if y1 - y0 < 36:
                continue
            for hasil, x0, x1 in ((kiri, awal[0] - 16, l // 2 + 5), (kanan, awal[1] - 16, l - 7)):
                s = slice(y0 + 4, y1 - 2)
                b = self._sel(beda[s, x0:x1], jingga[s, x0:x1], hijau[s, x0:x1], merah[s, x0:x1], 16)
                if b:
                    b["ikon"] = warna[s, max(4, x0 - 60):x0 + 18]
                    hasil.append(b)
        return kiri + kanan

    def _sel(self, beda, jingga, hijau, merah, mulai):
        """Satu barang di kertas dua kolom. `mulai`: sesudah kolom ini pasti bukan ikon lagi."""
        lengkap = hijau[:, mulai:].sum() > 40
        m = hijau if lengkap else jingga
        k = [(x + mulai, y, *p.shape) for x, y, p in potongan(m[:, mulai:]) if p.sum() >= 12 and p.shape[0] >= 9]
        jumlah, habis, bukan = None, False, np.zeros_like(jingga)
        if k:
            # Angkanya satu baris: ambil yang setinggi dan sederet dengan potongan paling kanan bawah.
            a = max(k, key=lambda q: (q[0] + q[3] if lengkap else q[0]))
            k = [q for q in k if abs(q[1] + q[2] / 2 - a[1] - a[2] / 2) < 9]
            x0, x1 = min(q[0] for q in k), max(q[0] + q[3] for q in k)
            y0, y1 = min(q[1] for q in k), max(q[1] + q[2] for q in k)
            jumlah = self.baca_jumlah(beda[max(0, y0 - 1):y1 + 1, max(0, x0 - 1):x1 + 1] > 150, lengkap)
            habis = jumlah is None and not lengkap and merah[y0:y1, x0:x1].sum() > 250
            bukan[max(0, y0 - 3):y1 + 3, max(0, x0 - 4):x1 + 4] = True
        tulis = (beda > 220) & ~bukan & ~hijau
        if tulis[:, mulai:].sum() < 40:
            return None
        # Ikon kadang mepet ke nama. Coba beberapa potongan, pakai yang paling mirip sebuah nama.
        nama, skor, selisih, x = self._nama_sel(tulis, mulai)
        baik = nama and skor >= COCOK_NAMA and selisih >= 0.04
        return {"nama": nama if baik else None, "gambar": kotak(tulis[:, x if baik else mulai:]), "jumlah": jumlah,
                "lengkap": bool(lengkap), **({"habis": True} if habis else {})}

    def _nama_sel(self, tulis, mulai):
        """(nama, skor, selisih, potong kiri). Kertasnya diam, jadi sel yang sama tidak dihitung dua kali."""
        kunci = tulis.shape, np.packbits(tulis).tobytes()
        if kunci in self._ingat_sel:
            return self._ingat_sel[kunci]
        terbaik, sudah = (None, 0.0, 0.0, mulai), set()
        for x in range(mulai + 4, -1, -2):
            m = kotak(tulis[:, x:])
            if m is None or m.shape in sudah:
                continue
            sudah.add(m.shape)
            terbaik = max(terbaik, (*self._paling_mirip(m, self.nama, 0.13), x), key=lambda c: c[1])
            if terbaik[1] > 0.88 and x <= mulai - 4:
                break
        if len(self._ingat_sel) > 60:
            self._ingat_sel.clear()
        self._ingat_sel[kunci] = terbaik
        return terbaik

    def _satu_kolom(self, beda, hijau, merah=None):
        lebar = beda.shape[1]
        mulai = self._awal_nama(beda)
        kolom = beda[:, lebar - LEBAR_JUMLAH:lebar - 7] > 150
        ada = kolom.any(1)
        ada[:TINGGI_JUDUL] = False
        hasil, y, tengah = [], 0, []
        while y < len(ada):
            if not ada[y]:
                y += 1
                continue
            y2 = y
            while y2 < len(ada) and ada[y2]:
                y2 += 1
            if y2 - y >= 9:
                c = (y + y2) // 2
                # Mulai dari kanan, ambil tulisan yang rapat (celah spasi nama lebih lebar).
                tinta = beda[y:y2, mulai:lebar - 7] > 150
                xs = np.where(tinta.any(0))[0]
                celah = np.where(np.diff(xs) > CELAH_JUMLAH)[0]
                x0 = xs[celah[-1] + 1] if len(celah) else xs[0]
                # Hijau dinilai dari angkanya sendiri. Ikon Gula, Sunlight, atau Wipol juga hijau kebiruan,
                # dan pesanan yang dikira sudah lengkap tidak akan pernah dilayani.
                h = hijau[y:y2, mulai:lebar - 7].copy()
                h[:, :max(0, x0 - 40)] = False
                lengkap = h[:, x0:].sum() > 40
                jumlah = self.baca_jumlah(tinta[:, x0:xs[-1] + 1], lengkap)
                if lengkap:                 # centang ada di kiri angka, jangan ikut terbaca sebagai nama
                    x0 = min(x0, np.where(h.sum(0) > 1)[0][0])
                tengah.append((c, mulai + max(1, x0 - 4)))
                hasil.append({"nama": None, "gambar": None, "jumlah": jumlah, "lengkap": bool(lengkap)})
                if jumlah is None and not lengkap and merah is not None and \
                        (merah[y:y2, mulai:lebar - 7] & tinta).sum() > 250:
                    hasil[-1]["habis"] = True       # tertulis HABIS: stoknya kosong, bukan angka yang kabur
            y = y2
        for i, (c, kanan) in enumerate(tengah):
            # Nama bisa dua baris ("Garam / Segitiga Emas"): ambil sampai batas baris tetangga.
            atas = max(TINGGI_JUDUL, c - 40, (tengah[i - 1][0] + c) // 2 if i else 0)
            bawah = min(c + 40, (tengah[i + 1][0] + c) // 2 if i + 1 < len(tengah) else c + 40)
            for y0, y1 in ((max(TINGGI_JUDUL, c - 25), c + 25), (atas, bawah)):
                m = beda[y0:y1, mulai:kanan] > 220
                hasil[i].update(nama=self.baca_nama(m), gambar=kotak(m))
                if hasil[i]["nama"]:
                    break
            if not hasil[i]["nama"]:
                # Batas ikon dan nama meleset: coba geser sedikit, pakai yang paling mirip sebuah nama.
                coba = [self._paling_mirip(beda[y0:y1, x:kanan] > 220, self.nama, 0.13)
                        for y0, y1 in ((max(TINGGI_JUDUL, c - 25), c + 25), (atas, bawah))
                        for x in range(max(40, mulai - 18), mulai + 13, 3)]
                nama, skor, selisih = max(coba, key=lambda n: n[1])
                if nama and skor >= COCOK_NAMA and selisih >= 0.04:
                    hasil[i]["nama"] = nama
        return hasil

    def _awal_nama(self, beda):
        return self._awal_tulisan(beda, 52, 92, KIRI_NAMA)

    @staticmethod
    def _awal_tulisan(beda, x0, x1, biasa):
        """Kolom tempat tulisan mulai: ujung celah kosong terlebar antara ikon dan tulisan."""
        kosong = ~(beda[TINGGI_JUDUL:, x0:x1] > 150).any(0)
        terbaik, sejak = (0, biasa), None
        for x, k in enumerate([*kosong, False]):
            if k and sejak is None:
                sejak = x
            elif not k and sejak is not None:
                terbaik, sejak = max(terbaik, (x - sejak, x0 + x)), None
        return terbaik[1] - 2 if terbaik[0] >= 5 else biasa

    @staticmethod
    def _tulisan(a, ambang):
        """Ambil huruf putih di dalam label gelap, buang sisa gambar barang."""
        m = a > ambang
        bersih = np.zeros_like(m)
        for x, y, k in potongan(m):
            h, w = k.shape
            if not (y > 0 and y + h < m.shape[0] and y + h / 2 >= 8 and h <= 26 and w <= 45):
                continue
            y0, x0 = max(0, y - 3), max(0, x - 3)
            sekitar = a[y0:y + h + 3, x0:x + w + 3][~m[y0:y + h + 3, x0:x + w + 3]]
            if len(sekitar) and np.percentile(sekitar, 40) < 70:
                bersih[y:y + h, x:x + w] |= k & (k.sum() >= 6)
        # Label selalu di tengah: mulai dari tengah, berhenti di celah yang lebih lebar dari spasi.
        kolom = np.where(bersih.any(0))[0]
        if len(kolom) == 0:
            return None
        grup = np.split(kolom, np.where(np.diff(kolom) > 13)[0] + 1)
        g = min(grup, key=lambda g: abs(g[0] + g[-1] - m.shape[1]) - len(g))
        bersih = bersih[:, g[0]:g[-1] + 1]
        baris = np.where(bersih.any(1))[0]
        grup = np.split(baris, np.where(np.diff(baris) > 8)[0] + 1)
        g = max(grup, key=lambda g: bersih[g[0]:g[-1] + 1].sum())
        bersih = bersih[g[0]:g[-1] + 1]
        return kotak(bersih) if bersih.sum() >= 60 else None

    def rak(self, layar, titik=None):
        """Slot rak yang sudah terbuka: [{potong, x, y, panel}]; x, y = titik ketuk."""
        hasil = []
        for panel, kolom, baris, naik in RAK:
            setengah = min(np.diff(kolom)) // 2 - 3
            for y in baris:
                for x in kolom:
                    if titik and titik != (x, y - naik):
                        continue
                    a = layar[y - 24:y + 38, x - setengah:x + setengah].min(2)
                    if (a[10:40] > PUTIH_AKTIF).sum() < 40:
                        continue
                    hasil.append({"potong": a, "x": x, "y": y - naik, "panel": panel})
        return hasil

    def _skor_label(self, nama, a):
        """Geser tulisan `nama` di sekitar tengah label, ambil kecocokan tertinggi."""
        a = np.clip(a.astype(np.float32), 0, 230)
        skor = 0.0
        for t in self.label[nama]:
            th, tw = t.shape
            if tw > a.shape[1] or th > a.shape[0]:
                continue
            g = 12 if a.shape[1] < 150 else 4       # letak kolom konter pulsa bergeser antar versi
            x0 = max(0, (a.shape[1] - tw) // 2 - g)
            area = a[4:, x0:x0 + tw + 2 * g]
            j = sliding_window_view(area, (th, tw)).reshape(-1, th * tw)
            j = j - j.mean(1, keepdims=True)
            v = (t - t.mean()).ravel()
            n = np.sqrt((j * j).sum(1) * (v * v).sum()) + 1e-6
            skor = max(skor, float((j @ v / n).max()))
        return skor

    def kenali_slot(self, r):
        """Nama barang di satu slot rak."""
        for ambang in AMBANG_HURUF:         # jalur cepat, cukup untuk hampir semua label
            m = self._tulisan(r["potong"], PUTIH_AKTIF * ambang)
            nama = self.baca_nama(m) if m is not None else None
            if nama and self._skor_label(nama, r["potong"]) >= 0.75:
                return nama
        nilai = sorted(((self._skor_label(n, r["potong"]), n) for n in self.label), reverse=True)
        return nilai[0][1] if nilai[0][0] >= COCOK_LABEL else None

    def masih_cocok(self, nama, layar, titik):
        """Pastikan slot yang diingat masih berisi barang itu dan sudah terbuka."""
        for r in self.rak(layar, titik):
            return self._skor_label(nama, r["potong"]) >= COCOK_LABEL
        return False

    def cari_di_rak(self, baris, rak):
        """Slot rak untuk satu baris pesanan, atau None."""
        if baris["nama"]:
            nilai = [(self._skor_label(baris["nama"], r["potong"]), r) for r in rak]
            batas, jarak = COCOK_LABEL, 0.08
        elif baris["gambar"] is not None:
            # Barang baru yang belum ada di template: bandingkan bentuk tulisannya langsung.
            a, nilai = baris["gambar"], []
            for r in rak:
                for ambang in AMBANG_HURUF:
                    b = self._tulisan(r["potong"], PUTIH_AKTIF * ambang)
                    if b is None or abs(np.log(a.shape[1] * b.shape[0] / a.shape[0] / b.shape[1])) > 0.13:
                        continue
                    w = max(4, round(H * a.shape[1] / a.shape[0]))
                    nilai.append((mirip(ubah_ukuran(a, H, w), ubah_ukuran(b, H, w)), r))
            batas, jarak = COCOK_NAMA, 0.08
        else:
            return None
        nilai.sort(reverse=True, key=lambda n: n[0])
        if not nilai or nilai[0][0] < batas:
            return None
        slot = nilai[0][1]
        if baris["nama"] and self.kenali_slot(slot) != baris["nama"]:
            return None          # slot itu lebih mirip barang lain
        for skor, r in nilai:
            if r is slot or nilai[0][0] - skor >= jarak:
                continue
            # "2 GB" dan "10 GB" skornya mepet: meragukan hanya kalau slot itu juga terbaca sebagai barang yang sama.
            if not baris["nama"] or self.kenali_slot(r) == baris["nama"]:
                return None
        return slot
