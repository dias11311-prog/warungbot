"""Ngojol (OjekKampung): menyetir, menghindar, mengambil koin, dan isi bensin kalau habis.

Jalannya selalu lurus dan kameranya tidak berputar, jadi gambar bisa dibuka jadi peta dari atas:
- titik hilangnya tetap di (1200, 351); tinggi di bawahnya disebut h
- letak samping v = (x - 1200) / h - c; c = geseran kamera; tepi jalan +-0,885, tiga lajur di -0,59 0 0,59
- jarak q = 1000 / h, berkurang 3,5 per detik di awal sampai 4,3 di akhir; jarak kenanya lihat DEPAN dan KOIN
Semua angka itu diukur dari rekaman pemain. Koordinat piksel layar 2400x1080.
"""
import threading

import numpy as np

from baca import Pembaca, kotak, potongan
from sampingan import Lomba

X0, Y0 = 1200, 351
TEPI, LAJUR = 0.885, (-0.59, 0.0, 0.59)
W = np.arange(-0.9, 0.9001, 0.0125)
Q = np.arange(1.45, 8.6, 0.05)
H = 1000 / Q
LAJU, SAMPING = 3.6, 2.1                    # q per detik; pindah samping per detik (joystick penuh)
NAIK = 0.3                                  # seberapa cepat dugaan laju penuh dinaikkan
REMAN, PELAN, CEPAT = 0.55, 5.0, 2.3        # laju selama direm (bagian dari laju penuh); melambat dan melaju lagi per detik
KAMERA, IKUT = 3.3, 0.515                   # kamera mengejar -0,515 x letak motor, 3,3 per detik
# Diukur dari rekaman saat nyawanya turun: lubang dan polisi tidur kena saat tepi depannya di q 1,5, kendaraan di q 2,0.
DEPAN = {"rintangan": 1.6, "kendaraan": 2.25}
BELAKANG = 1.3                              # sudah lewat kalau ujung belakangnya di sini
SELA = {"rintangan": (0.5, 0.2), "kendaraan": (0.4, 0.004)}     # daerah nyaris kena: (panjang, bagian ruginya)
# Sasarannya bintang 3: hasil 91% masih bintang 3, 86% sudah 2, jadi paling banyak satu kali kena. Hasil = 40% + 0,6 x nyawa;
# lubang atau polisi tidur -12..24% nyawa (setengahnya kalau sambil direm), menabrak kendaraan langsung 0%. Koin cuma Rp500.
BERAT = {"rintangan": 180, "kendaraan": 1000}
MEPET = {"rintangan": (0.14, 0.03), "kendaraan": (0.19, 0.03)}     # jarak samping: (peluang kena 50%, lebar peralihannya)
BARU, DUGA, HANTU = 0.6, 0.4, 0.05           # belum tentu ada: baru terlihat sekali, tertutup kendaraan, kendaraan jauh yang meragukan
UJUNG = 0.15, 0.25, 0.7                     # kendaraan di samping yang tidak terlihat: letaknya meleset segini, tambah segini per detik, paling banyak segini
DETIK_AMAN = 0.45, 0.01                     # jarak ke kendaraan di depan paling sedikit segini detik; di bawah itu bagian ruginya segini
RAGU = 0.3                                  # tambahan jarak aman ke depan dan belakang kendaraan per detik ke depan
CADANGAN = 4.5                              # detik yang disisakan sebelum waktunya habis
TELAT = 250                                 # ongkos mengerem waktu waktunya sudah mepet: di antara lubang dan menabrak kendaraan
Q_KM = 34                                   # jarak q dalam satu kilometer di layar
TIP = 1.7, 210                              # tulisan "+Rp500 tip": terlihat selama ini (detik), sejauh ini dari tengahnya (piksel)
KOIN, LAYANG = 2.05, 0.78                   # koin terambil di jarak 2,05; melayang, jadi jarak aslinya 0,78 x yang terlihat
UNTUNG = 14                                 # nilai satu koin, bandingkan dengan BERAT
SOROT = np.array((0.675, 0.6, 0.43), np.float32)    # arah warna sorot lampu jalan di aspal malam
GAGANG, JAUH, REM = (289, 909), 105, (2130, 945)
SEPAKAT = 9.0                               # beda warna yang masih dihitung sama waktu memilih warna aspal
SAMAR = 9, 14                               # beda warna dari aspal di siang hari; aspalnya sendiri cuma goyang 1-3
PANJANG = {"rintangan": 0.45, "kendaraan": 1.3}       # rintangan: lubang dan polisi tidur, selebar satu lajur
MOTOR, TRUK = (0.37, 0.6), (0.54, 2.7)      # (lebar, panjang): kendaraan sempit itu motor, yang lebar itu truk atau bus



def panjang(o):
    """Panjang benda ke depan. "ekor": badannya masih terlihat di samping kita, jadi pasti lebih panjang dari dugaan;
    "habis": ujung belakangnya sudah terlihat lewat."""
    if "habis" in o:
        return o["habis"]
    n, w = PANJANG[o["jenis"]], o["v1"] - o["v0"]
    if w > 0.4 and max(-o["v0"], o["v1"]) > 0.68:       # sisi luarnya terpotong tepi jalan: lebarnya dari sisi dalamnya
        w = max(w, 2 * (LAJUR[2] - min(abs(o["v0"]), abs(o["v1"]))))
    if o["jenis"] == "kendaraan":
        n = MOTOR[1] if w < MOTOR[0] else float(np.interp(w, (0.48, TRUK[0]), (n, TRUK[1])))      # di batasnya: ambil yang lebih panjang
    return max(n, o.get("ekor", 0))


def meleset(o, t):
    """Seberapa jauh letak kendaraan ini mungkin meleset, karena sejak terakhir terlihat cuma dihitung."""
    return 0.0 if o["jenis"] != "kendaraan" else min(UJUNG[2], UJUNG[0] + UJUNG[1] * max(0.0, t - o["t"]))


def laju_mungkin(o):
    """Laju kendaraan yang mungkin. Dari rekaman: yang melawan arah selalu di lajur kanan, yang di kiri dan tengah selalu searah."""
    return (1.6, -1.7) if o["v0"] + o["v1"] > 0.6 else (1.6,)


def laju_awal(n):
    return laju_mungkin(n)[0] if n["jenis"] == "kendaraan" and len(laju_mungkin(n)) == 1 else 0.0


def diam(o):
    """Koin, lubang, dan polisi tidur di kejauhan mirip kendaraan. Bedanya: kendaraan berjalan, mereka diam (koin terlihat -1)."""
    return -1.35 < o.get("mentah", 9) < 0.7


def percaya(o, t):
    """Seberapa yakin benda ini benar ada di situ (0..1)."""
    if "duga" in o:
        return DUGA
    if o["jenis"] != "kendaraan":
        return BARU if o["n"] < 2 else 1.0
    if o["v1"] - o["v0"] > 0.85 and t - o["t"] > 0.15:        # tidak ada kendaraan selebar ini: beberapa benda yang sempat menyatu
        return HANTU
    if o["q"] < 3.5:
        return BARU if o["n"] < 2 else DUGA if o["n"] < 6 and t - o["t"] > 0.25 else 1.0
    return HANTU if o["n"] < 2 or diam(o) else 0.4 if o["n"] < 4 else 1.0


def kotak_rata(m, ry, rx):
    p = np.pad(m.astype(np.float32), ((ry + 1, ry), (rx + 1, rx))).cumsum(0).cumsum(1)
    d, e = 2 * ry + 1, 2 * rx + 1
    return (p[d:, e:] - p[:-d, e:] - p[d:, :-e] + p[:-d, :-e]) / (d * e)


def geseran(a, dekat=None):
    """(c, nilai): geseran kamera dari letak garis putih jalan.

    dekat: (c gambar lalu, geseran paling jauh sejak itu). Jarak antargaris sama, jadi kalau satu garis tertutup truk,
    tergeser satu lajur pun kelihatan cocok; tanpa batas ini semua benda ikut pindah lajur.
    """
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
    if dekat is not None:
        boleh = np.where(np.abs(c - dekat[0]) <= dekat[1], n, -1.0)
        if boleh.max() > 0.45 * n.max():
            n = boleh
    i = int(n.argmax())
    return float(c[i]), float(n[i]) / len(h)


def dari_atas(a, c):
    y = (Y0 + H).astype(int)[:, None]
    x = (X0 + (W[None] + c) * H[:, None]).astype(int).clip(0, 2397)
    return ((a[y, x].astype(np.int16) + a[y, x + 2] + a[y - 2, x] + a[y - 2, x + 2]) // 4).astype(np.int16)


Q_GARIS = np.arange(2.5, 6.2, 0.02)


def garis_putus(a, c):
    """Terangnya kedua garis putus-putus menurut jarak, untuk mengukur laju motor."""
    h, hasil = 1000 / Q_GARIS, []
    y = (Y0 + h).astype(int)
    terang = lambda v: a[y, (X0 + (v + c) * h).astype(int).clip(0, 2399)].min(1).astype(np.float32)
    for v in (-0.295, 0.295):
        g = np.max([terang(v + d) for d in (-0.03, -0.02, -0.01, 0, 0.01, 0.02, 0.03)], 0)
        hasil.append((g - np.median(terang(v + 0.12)) - 25).clip(0, 60))
    return np.stack(hasil)


def laju_garis(lama, baru, dt, kira):
    """Laju motor dari geseran garis putus-putus di antara dua gambar, atau None kalau tidak jelas.

    Hanya dicari di sekitar `kira`: kendaraan yang sedang diikuti diam di layar dan mudah dikira garis jalan.
    """
    if not 0.04 < dt < 0.3:
        return None
    nilai = []
    for n in range(int(0.72 * kira * dt / 0.02), int(min(1.35 * kira * dt, 1.3) / 0.02) + 2):
        x, y = lama[:, n:], baru[:, :baru.shape[1] - n]
        nilai.append((float((x * y).sum() / (np.sqrt((x * x).sum() * (y * y).sum()) + 1)), n))
    if not nilai or max(nilai)[0] < 0.8:
        return None
    n = max(nilai)[1]
    if n in (nilai[0][1], nilai[-1][1]):    # masih menanjak di ujung: puncaknya di luar
        return None
    return n * 0.02 / dt


def runtun(m):
    """[(awal, akhir)] deretan True."""
    i = np.flatnonzero(np.diff(np.concatenate(([0], m.astype(np.int8), [0]))))
    return list(zip(i[::2], i[1::2]))


class Ingatan(list):
    """Warna tiap lajur belakangan ini. Dicatat menurut waktu, bukan tiap gambar: mata cepat melihat 3 kali lebih sering."""
    saat = terakhir = hasil = None

    def perlu(self):
        """Sudah waktunya mencatat? Di antaranya hasil yang lama dipakai lagi: aspalnya tidak berubah secepat itu."""
        return self.saat is None or self.terakhir is None or len(self) < 4 or not 0 <= self.saat - self.terakhir <= 0.35

    def catat(self, kini):
        self.append(kini)
        self.terakhir = self.saat
        del self[:-24]                      # sekitar 8 detik
        return np.concatenate(self)


def warna_aspal(b, ingat):
    """(warna biasa, warna tergelap) aspal tiap jarak. `ingat`: Ingatan dari gambar-gambar sebelumnya.

    Truk di dekat motor bisa menutupi lebih dari separuh jalan, dan selagi mengerem ia lama di jarak yang sama. Jadi tiap
    lajur di tiap gambar punya satu suara, dan yang dipakai warna yang paling banyak disepakati: warna truk beda-beda, aspal tidak.
    """
    if ingat is not None and not ingat.perlu():
        return ingat.hasil
    n = np.arange(len(b))
    dekat = np.clip(n[::4, None] + np.arange(-14, 15, 2), 0, len(b) - 1)

    def halus(x):
        return np.median(x[dekat], 1)

    def penuh(y):
        return np.stack([np.interp(n, n[::4], y[:, k]) for k in range(3)], 1)
    jalan = b[:, np.abs(W) < 0.84]
    kini = np.stack([halus(np.median(jalan, 1)), halus(np.percentile(jalan[:, ::3], 15, axis=1))])
    if ingat is None:
        return np.stack([penuh(y) for y in kini]).astype(np.float32)
    lajur = [b[:, np.abs(W - v) < 0.2][:, ::2] for v in LAJUR]
    suara = ingat.catat(np.stack([kini] + [np.stack([halus(np.median(x, 1)), halus(np.percentile(x, 15, axis=1))]) for x in lajur]).astype(np.float32))
    hasil = []
    for x in suara.transpose(1, 2, 0, 3):   # (jarak, suara, warna)
        d = ((x[:, :, None] - x[:, None]) ** 2).sum(3)
        sama = np.exp(-d / (2 * SEPAKAT ** 2))
        berat = np.take_along_axis(sama, sama.sum(2).argmax(1)[:, None, None], 1)[:, 0]
        hasil.append(penuh((x * berat[..., None]).sum(1) / berat.sum(1)[:, None]))
    ingat.hasil = np.stack(hasil).astype(np.float32)
    return ingat.hasil


def pengendara(a, c, v, q, aspal):
    """Di atas bulatan kuning ada orangnya? Koin melayang sendirian, motor kuning selalu ada pengendaranya."""
    h = 1000 / q
    x, y = X0 + (v + c) * h, Y0 + h
    y0, y1, x0, x1 = (int(n) for n in (y - 0.29 * h, y - 0.11 * h, x - 0.045 * h, x + 0.045 * h + 1))
    r = a[max(0, y0):y1, max(0, x0):x1].astype(np.int16)
    if not r.size:
        return False
    jalan = aspal[int(np.abs(H - 0.8 * h).argmin())]
    # Bajunya gelap dari pinggang sampai helm. Trotoar di pinggir belang putih, jadi tidak ikut lolos.
    if jalan[2] > jalan[0] + 12 and jalan.mean() < 105:            # malam: aspalnya sendiri sudah gelap
        return bool((r.max(2) < 0.62 * jalan.max()).mean() > 0.72)
    return bool((r.max(2) < jalan.max() - 14).mean() > 0.55)


BADAN = 430                                 # mulai baris ini ke bawah di depan kita: motor sendiri


def _cuma_isi_lubang(benda, beda, jingga, x, c, i, v0, v1):
    """Sisa gelap di dalam cincin lubang? Kendaraan sungguhan berdiri: di atasnya ada badannya."""
    q, tengah = float(Q[i]), (v0 + v1) / 2
    dekat = [o for o in benda if o["jenis"] == "rintangan" and -0.3 < q - o["q"] < 0.75 and o["v0"] < tengah < o["v1"]]
    # Separuh cincinnya bisa tertutup truk, jadi tiap sisinya dilihat sendiri.
    if not any(jingga[(np.abs(Q - o["q"] - 0.2) < 0.5)][:, np.abs(W - (o["v0"] + o["v1"]) / 2 - s) < 0.18].mean() > 0.06 for o in dekat for s in (-0.18, 0.18)):
        return False                        # polisi tidur: kuning, bukan jingga
    lebar = min(0.12, max(0.05, (v1 - v0) / 2))
    atasnya = ((H > 0.45 * H[i]) & (H < 0.75 * H[i]))[:, None] & (np.abs(x - (tengah + c) * H[i]) < lebar * H[i])
    return not atasnya.any() or float(beda[atasnya].mean()) < 0.22


def lihat(a, c, p=None, ingat=None, awal=False, lantai=None, tip=True):
    """Isi jalan dari satu gambar: (benda, koin). benda: [{jenis, v0, v1, q}], koin: [(v, q)].

    lantai: daftar yang diisi [peta "bukan aspal" (jarak x samping), malam?], untuk memeriksa benda yang diingat.

    tip: baru saja mengambil koin, jadi tulisan "+Rp500 tip" mungkin ada di depan motor. Di luar itu yang kuning di situ
    motor orang lain.

    awal: tulisan "MULAI!" mungkin masih melintang di tengah layar, jadi daerahnya diabaikan.
    """
    b = dari_atas(a, c)
    aspal, dasar = warna_aspal(b, ingat)[:, :, None]
    d = b - aspal
    malam = float(aspal[..., 2].mean()) > float(aspal[..., 0].mean()) and float(aspal.mean()) < 105    # siang juga agak biru, tapi terang
    if malam:                               # sorot lampu jalan: terang ke satu arah warna saja
        e = b - dasar
        s = (e @ SOROT).clip(0, 185)[..., None]
        beda = np.abs(e - s * SOROT).max(2) > 21
    else:
        beda = (np.abs(d - d.mean(2, keepdims=True)).max(2) > SAMAR[0]) | (np.abs(d).max(2) > SAMAR[1])
        tepi = np.abs(W) > 0.78             # garis tepi jalan bisa meleset sedikit
        beda[:, tepi] &= np.abs(d[:, tepi]).max(2) > 38
    k = np.minimum(b[..., 0], b[..., 1]) - b[..., 2]
    ka = np.minimum(aspal[..., 0], aspal[..., 1]) - aspal[..., 2]
    kuning = (k - ka > 42) & (b[..., 0] - b[..., 1] < 50) & (b[..., 0] > 120)
    jingga = (b[..., 0] - b[..., 2] > 90) & (b[..., 0] - b[..., 1] > 48) & (b[..., 1] - b[..., 2] > 20) & (d[..., 0] > 40) & \
        (1.4 * (b[..., 1] - b[..., 2]) > b[..., 0] - b[..., 1])
    if p is not None:                       # motor sendiri dan tulisan "+Rp500 tip" di depannya
        beda &= ~((np.abs(W - p) < 0.19)[None] & (H > BADAN)[:, None])
        if tip:
            emas = (b[..., 0] - b[..., 2] > 45) & (b[..., 0] - b[..., 1] < 75) & (np.abs(W - p) < 0.42)[None] & \
                ((H > 365) & (H < 480))[:, None]
            beda &= kotak_rata(emas, 2, 3) < 0.04
            kuning &= ~((np.abs(W - p) < 0.42)[None] & ((H > 385) & (H < 470))[:, None])
    dalam = np.abs(W) < 0.84
    kotor = beda.copy()
    if lantai is not None:
        lantai[:] = [kotor, malam]
    if awal:
        x = X0 + (W[None] + c) * H[:, None]
        tulisan = (np.abs(x - 1165) < 255) & ((H > 180) & (H < 345))[:, None]
        beda &= ~tulisan
        kuning &= ~tulisan
    benda, koin = [], []

    # Polisi tidur: garis kuning yang memenuhi lajurnya. Selalu ada satu lajur yang kosong.
    # Dibandingkan juga dengan aspal di depan-belakangnya, karena di bawah lampu jalan warnanya pudar.
    # Mobil merah tidak ikut: hijaunya jauh lebih kecil daripada merahnya.
    kabut = 26 if malam else np.interp(Q, (3.6, 5), (24, 11))[:, None]
    tua = 1.4 * (b[..., 1] - b[..., 2]) > b[..., 0] - b[..., 1]
    pita = (kuning | ((k - kotak_rata(k, 14, 0) > kabut) & (b[..., 0] > b[..., 2]))) & tua
    merah = (b[..., 0] - b[..., 1] > 70) & (b[..., 0] - b[..., 2] > 70) & ~tua & (b[..., 0] > 110)
    # Badan skuter: kuning kusam, beda dari cincin jingga lubang dan dari koin yang emas terang.
    kusam = kuning & (0.7 * (b[..., 1] - b[..., 2]) > b[..., 0] - b[..., 1]) & (b[..., 0] < (185 if malam else 235))
    for v in LAJUR:
        lajur = np.abs(W - v) < 0.22
        isi = kotak_rata((pita[:, lajur].mean(1) > 0.6)[:, None], 1, 0)[:, 0] > 0.3
        for i0, i1 in runtun(isi):
            depannya = kotor[max(0, i0 - 9):max(0, i0 - 2)][:, lajur]
            if len(depannya) > 3 and depannya.mean() > 0.6:         # tidak ada aspal di depannya: itu muatan atau atap truk
                continue
            if Q[i1 - 1] - Q[i0] < 1.3 and Q[i0] < 7.1:
                q = float(Q[min(i0 + 1, len(Q) - 1)])
                # Cincin lubang terbaca dua kali: tepi depan dan tepi belakangnya.
                if not any(o["v0"] == v - 0.33 and q - o["q"] < 0.7 for o in benda):
                    benda.append({"jenis": "rintangan", "v0": v - 0.33, "v1": v + 0.33, "q": q})
                daerah = slice(max(0, i0 - 3), i1 + 4), np.abs(W - v) < 0.36
                # Motor yang sedang melintas di atasnya jangan ikut terhapus: yang dihapus cuma belang kuning-hitamnya.
                beda[daerah] &= (kotak_rata(pita, 1, 2) < 0.12)[daerah] | merah[daerah]
                kuning[daerah] = False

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
        # Koin selalu emas terang, juga di malam hari. Motor kuning lebih redup, lampu depannya pucat; pengendaranya
        # yang berbaju gelap nyaris tidak kelihatan di aspal malam. Yang tidak pasti koin dibiarkan jadi benda biasa.
        warna = np.median(b[i0:i1, j0:j1][petak], 0)
        emas = warna[0] > (150 if Q[i] > 6 else 198 if malam else 212) and warna[1] - warna[2] > (45 if Q[i] > 6 or not malam else 66)
        kerucut = malam and not emas and warna[0] - warna[1] > 16 and warna[1] - warna[2] < 45      # jingga-putih, di pinggir lubang
        if kerucut:
            beda[max(0, i0 - 2):i1 + 3, max(0, j0 - 2):j1 + 2] = False
        elif 0.05 <= lebar * 0.0125 <= 0.24 and luar.mean() < 0.3 and (emas or not malam):
            v, q = float(W[j0] + xx.mean() * 0.0125), float(Q[i0] + yy.mean() * 0.05)
            if not emas or pengendara(a, c, (v + c) * 0.95 - c, q, aspal[:, 0]):        # badan motor kuning, bukan koin
                benda.append({"jenis": "kendaraan", "v0": v - 0.17, "v1": v + 0.17, "q": max(1.45, q - 0.15)})
                h = 1000 / q                # pengendaranya sudah terhitung
                beda &= ~((np.abs((W[None] + c) * H[:, None] - (v + c) * h) < 0.17 * h) & ((H > 0.6 * h) & (H < 1.15 * h))[:, None])
            else:
                koin.append(((v + c) * 0.95 * LAYANG - c, q))
                sisi = kusam[i0:i1, j0:j1]
                if malam and q < 6 and sisi.sum() > max(12, 0.3 * petak.sum()):     # koinnya melayang di depan skuter
                    y, u = np.nonzero(sisi)
                    u = float(W[j0] + u.mean() * 0.0125)
                    benda.append({"jenis": "kendaraan", "v0": u - 0.17, "v1": u + 0.17, "q": max(1.45, float(Q[i0 + y.min()]) - 0.1)})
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
    semua = beda.copy()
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
        rata = False
        if not (lubang or malam) and Q[i] > 3.6:       # kendaraan berdiri tegak; lubang dan polisi tidur di kejauhan cuma pita tipis
            atasnya = ((H > 0.5 * H[i]) & (H < 0.8 * H[i]))[:, None] & (np.abs(x - (v0 + v1 + 2 * c) / 2 * H[i]) < max(0.05, (v1 - v0) / 2) * H[i])
            rata = semua[atasnya].mean() < 0.12 if atasnya.any() else False
        x0, x1 = (v0 + c) * H[i] - 0.04 * H[i], (v1 + c) * H[i] + 0.04 * H[i]
        tutup = (x >= x0) & (x <= x1) & ((H > (max(0.72, Q[i] / (Q[i] + 0.7)) if lubang or rata else 0.33) * H[i]) & (H <= H[i] + 1))[:, None]
        if rata:
            t = min(LAJUR, key=lambda v: abs(v - (v0 + v1) / 2))
            if v1 - v0 > 0.3 and abs(t - (v0 + v1) / 2) < 0.2:
                benda.append({"jenis": "rintangan", "v0": t - 0.33, "v1": t + 0.33, "q": float(Q[i])})
        elif not lubang and merah[i:i + 9, r[0]:r[1]].sum() < 6 and \
                (not malam or kusam[i:i + 9, r[0]:r[1]].sum() < max(10, 0.3 * bagian.sum())) and _cuma_isi_lubang(benda, semua, jingga, x, c, i, v0, v1):
            pass
        elif v1 - v0 > 0.07:
            tengah, w = (v0 + v1) / 2, max(0.17, (v1 - v0) / 2)
            if not lubang:
                v0, v1 = tengah - w, tengah + w
            benda.append({"jenis": "rintangan" if lubang else "kendaraan", "v0": v0, "v1": v1, "q": float(Q[i])})
        tutup |= kotak_rata(tutup, 1, 3) > 0
        beda &= ~tutup
        padat = kotak_rata(beda, 1, 5) * dalam[None]
        padat[:i + 1, r[0]:r[1]] = 0
    benda = [o for o in benda if o["v1"] - o["v0"] < 1.25]        # selebar seluruh jalan: tulisan atau beda warna aspal
    # Mobil gelap di malam hari sering cuma terlihat kedua sisinya: dua "motor" yang menempel di jarak yang sama itu satu mobil.
    for o in [o for o in benda if o["jenis"] == "kendaraan"]:
        for b in benda:
            if b is not o and b["jenis"] == "kendaraan" and abs(b["q"] - o["q"]) < 0.25 and -0.1 < b["v0"] - o["v1"] < 0.12 and b["v1"] - o["v0"] < 0.75:
                b["v0"], b["q"] = o["v0"], min(b["q"], o["q"])
                benda = [x for x in benda if x is not o]
                break
    # Di kejauhan malam hari sorot lampu masih mirip mobil. Yang di dekat roda itu motor sendiri.
    benda = [o for o in benda if o["jenis"] == "rintangan" or (o["q"] < (7.2 if malam else 8) and not (
        p is not None and o["q"] < 2 and abs((o["v0"] + o["v1"]) / 2 - p) < 0.25))]
    benda = [o for o in benda if o["jenis"] == "kendaraan" or not any(
        b["jenis"] == "kendaraan" and b["q"] + 0.3 < o["q"] < (2.4 if b["v1"] - b["v0"] > 0.4 else 1.6) * b["q"] and
        min((b["v1"] + c) / b["q"], (o["v1"] + c) / o["q"]) - max((b["v0"] + c) / b["q"], (o["v0"] + c) / o["q"]) > 0.7 * (o["v1"] - o["v0"]) / o["q"]
        for b in benda)]                    # tertutup kendaraan, jadi mustahil terlihat: itu bagian badannya
    # Koin selalu di tengah lajur; kuning di ujung lubang itu kerucutnya.
    koin = [(min(LAJUR, key=lambda t: abs(v - t)), q * LAYANG) for v, q in koin if min(abs(v - t) for t in LAJUR) < 0.2 and not any(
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
    """Ingatan tentang benda di jalan. Letaknya disimpan sebagai jarak q dari kamera; "u" = laju bendanya sendiri.

    Lubang, polisi tidur, dan koin diam (u = 0). Kendaraan searah sekitar +1,8 dan yang berlawanan sekitar -1,7,
    jadi seberapa cepat mendekatnya tergantung laju motor kita saat itu (termasuk waktu mengerem).
    """

    def __init__(self):
        self.benda, self.koin, self.t, self.t_isi = [], [], None, None
        self.v, self.penuh, self.jarak = LAJU, LAJU, 0.0    # laju sekarang, laju tanpa rem, jarak yang sudah ditempuh
        self.t_rem = -9.0
        self.tip = []                       # [(waktu, kolom layar)] saat koin terambil

    def catat_tip(self, t, p, c):
        """Koin terambil: tulisan "+Rp500 tip" muncul di atas motor, lalu diam di kolom layar itu walau motornya sudah pindah."""
        self.tip = [k for k in self.tip if t - k[0] < TIP[0]]
        if any(k["q"] < 2.7 and abs(k["v"] - p) < 0.3 for k in self.koin):
            self.tip.append((t, (p + c) * 695))

    def _tulisan(self, n, c):
        """Kendaraan baru ini sebenarnya tulisan tip? Kendaraan sungguhan sudah kelihatan dari jauh, tidak muncul tiba-tiba di situ."""
        if n["jenis"] != "kendaraan" or not 1.9 < n["q"] < 3.4 or n["v1"] - n["v0"] > 0.6:
            return False
        x = ((n["v0"] + n["v1"]) / 2 + c) * 1000 / n["q"]
        return any(abs(x - k[1]) < TIP[1] for k in self.tip)

    def _laju(self, dt, rem):
        """(laju rata-rata selama dt, laju sesudahnya) menurut fisika motornya."""
        tuju = self.penuh * REMAN if rem else self.penuh
        baru = max(tuju, self.v - (PELAN if rem else 0.5) * dt) if tuju < self.v else min(tuju, self.v + CEPAT * dt)
        return (self.v + baru) / 2, baru

    def maju(self, t, rem=False):
        """Majukan semua benda ke waktu t."""
        if self.t is None:
            self.t = t
            return
        dt = max(0.0, t - self.t)
        rata, self.v = self._laju(dt, rem)
        self.t = t
        if rem:
            self.t_rem = t
        self._geser(rata * dt)
        for o in self.benda + self.koin:
            o["q"] += o["u"] * dt

    def _geser(self, jarak):
        self.jarak += jarak
        for o in self.benda + self.koin:
            o["q"] -= jarak

    def betulkan(self, terukur, kira, dt, rem):
        """terukur: laju motor dari garis putus-putus jalan; kira: laju menurut hitungan sendiri selama itu; dt: sejak gambar lalu.

        Sedikit-sedikit: jam gambarnya sendiri goyang belasan milidetik, jadi satu ukuran bisa meleset 10%.
        """
        k = min(0.7, dt / 0.16) * min(0.6, max(-0.6, terukur - kira))
        self.v = min(6.0, max(0.0, self.v + k))
        self._geser(k * dt)
        # Sehabis mengerem motornya masih menambah laju, jadi laju yang kurang waktu itu bukan laju penuhnya.
        if not rem and abs(self.v - self.penuh) < 0.5 and (self.v > self.penuh or self.t - self.t_rem > 1.0):
            # Tanpa rem mustahil lebih laju dari laju penuh, jadi kalau terukur lebih, dugaan laju penuhnya yang kurang.
            self.penuh += min(NAIK, (4.0 if self.v > self.penuh else 1.2) * dt) * (self.v - self.penuh)

    def _laju_benda(self, o):
        """Perkirakan laju kendaraan dari catatan letaknya di jalan."""
        r = o["catat"]
        lama = r[-1][0] - r[0][0]
        if len(r) < 3 or lama < 0.22:
            return
        t, s = np.array(r).T
        u = float(np.polyfit(t - t[0], s, 1)[0])
        o["mentah"] = u
        dekat = min(laju_mungkin(o), key=lambda m: abs(m - u))
        yakin = min(0.5, lama / 1.4)        # lajunya memang cuma dua macam itu; sisanya derau
        u = yakin * u + (1 - yakin) * dekat
        o["u"], o["pasti"] = min(2.6, max(0.6 if len(laju_mungkin(o)) == 1 else -2.8, u)), True

    @staticmethod
    def _bergerak(o):
        """Benar-benar kendaraan yang berjalan, bukan lubang yang dari jauh mirip kendaraan? Lubang itu diam."""
        return o["jenis"] == "kendaraan" and o["n"] > 2 and abs(o.get("mentah", 0)) > 0.75

    def _cocok(self, daftar, lihat, t, benda, c, p=None, koin=()):
        baru = []
        batas = 1000 / BADAN
        lama = min(1.0, (t - self.t_isi) / 0.11) if self.t_isi is not None else 1.0     # "hilang" dihitung per 0,11 detik, bukan per gambar

        def terpotong(o, n):
            """Kendaraan tepat di depan: roda dan badannya tertutup motor kita, yang terlihat cuma bagian atasnya."""
            return (p is not None and o["jenis"] == n["jenis"] == "kendaraan" and o["n"] > 2 and o["q"] < batas + 0.25 and
                    o["q"] < n["q"] < o["q"] + 1.5 and n["q"] > batas - 0.05 and abs((o["v0"] + o["v1"]) / 2 - p) < 0.28)
        def tumpang(o, n):
            return min(o["v1"], n["v1"]) - max(o["v0"], n["v0"])
        for n in sorted(lihat, key=lambda n: n["q"]):
            def jauh(o):
                pilihan = [o["q"]]
                if o["jenis"] == "kendaraan" and not o["pasti"]:    # belum tahu arahnya: dua-duanya mungkin
                    pilihan += [o["q"] + u * (t - o["t"]) for u in laju_mungkin(o) if u != o["u"]]
                return min(abs(q - n["q"]) for q in pilihan)
            calon = [o for o in daftar if o["t"] < t and (jauh(o) < 0.4 + 0.05 * o["q"] or terpotong(o, n)) and
                     not (n["jenis"] == "rintangan" and self._bergerak(o)) and        # melewati lubang
                     (abs(o["v"] - n["v"]) < 0.17 if n["jenis"] == "koin" else tumpang(o, n) > (0.08 if n["jenis"] == "kendaraan" else 0.2))]
            if n["jenis"] == "kendaraan" and not any(o["jenis"] == "kendaraan" and o["n"] > 2 for o in calon) and self._tulisan(n, c):
                continue
            if not calon:
                # Yang muncul tiba-tiba di dekat motor biasanya tulisan atau panah, kecuali kendaraan di lajur sebelah.
                sebelah = n["jenis"] == "kendaraan" and p is not None and abs((n["v0"] + n["v1"]) / 2 - p) > 0.3
                if n["q"] > (2.2 if n["jenis"] == "koin" else 1.7 if sebelah else 2.8):
                    baru.append({**n, "u": laju_awal(n), "pasti": n["jenis"] != "kendaraan", "t": t, "n": 1, "hilang": 0,
                                 "catat": [(t, n["q"] + self.jarak)]})
                continue
            geser = (lambda o: 0.0) if n["jenis"] == "koin" else lambda o: abs(o["v0"] + o["v1"] - n["v0"] - n["v1"]) / 2
            o = min(calon, key=lambda o: jauh(o) + 0.3 * (o["jenis"] != n["jenis"]) + 1.5 * geser(o))
            if n["jenis"] == "kendaraan" and (n["q"] < 1.7 or terpotong(o, n)):     # ujungnya sudah tidak kelihatan
                o["t"], o["hilang"] = t, 0
                continue
            # Lubang yang sudah jelas tidak berubah jadi kendaraan gara-gara satu dua gambar yang rancu.
            if o["jenis"] == "rintangan" and n["jenis"] == "kendaraan" and o["n"] > 3 and "duga" not in o:
                o["rancu"] = o.get("rancu", 0) + 1
                if o["rancu"] < 4:
                    o["t"], o["hilang"] = t, 0
                    continue
            o["rancu"] = 0
            # Makin dekat makin jelas: jenis dan lebar terbaru yang dipakai.
            if o["jenis"] == n["jenis"] == "kendaraan" and o["n"] > 1:
                o["v0"], o["v1"] = 0.5 * (o["v0"] + n["v0"]), 0.5 * (o["v1"] + n["v1"])
            else:
                if o["jenis"] != n["jenis"]:
                    o["u"], o["pasti"], o["catat"] = laju_awal(n), n["jenis"] != "kendaraan", []
                o.update({k: n[k] for k in ("v0", "v1", "v", "jenis") if k in n})
            # Persis di depan kita, roda dan badan bawahnya tertutup motor sendiri: yang terbaca lebih jauh dari aslinya.
            tertutup = (p is not None and o["jenis"] == "kendaraan" and o["n"] > 3 and n["q"] > o["q"] and n["q"] < 3.6 and
                        abs((o["v0"] + o["v1"]) / 2 - p) < 0.28)
            o["q"] += (0.15 if tertutup else 0.7) * (n["q"] - o["q"])
            o["t"], o["n"], o["hilang"] = t, o["n"] + 1, 0
            o.pop("duga", None)
            if n["jenis"] == "kendaraan":
                if not tertutup:
                    o["catat"] = [k for k in o["catat"] if t - k[0] < 1.0] + [(t, n["q"] + self.jarak)]
                    self._laju_benda(o)
        for o in daftar:
            if o["jenis"] == "kendaraan" and t - o["t"] > (2 if o["q"] < batas and p is not None and abs((o["v0"] + o["v1"]) / 2 - p) < 0.28 else 0.9) and o["q"] > 1.9:
                o["hilang"] = 3             # sudah lama tidak kelihatan
            elif o["t"] < t and ((2.3 < o["q"] < 5.5) if o["jenis"] == "koin" else 2.9 < o["q"] < 7):
                u = (o["v0"], o["v1"]) if "v0" in o else (o["v"], o["v"])
                # Tertutup kendaraan di depannya? Dihitung di kolom layar, karena kendaraannya tinggi.
                tutup = any(b["q"] + 0.2 < o["q"] < 3 * b["q"] and b["jenis"] == "kendaraan" and
                            (b["v0"] + c) / b["q"] < (u[1] + c) / o["q"] and (b["v1"] + c) / b["q"] > (u[0] + c) / o["q"]
                            for b in benda)
                # Motor di atas polisi tidur atau lubang sering menyatu dengan belangnya, dan koin bisa menutupinya.
                if self._bergerak(o):
                    tutup = tutup or any(b["jenis"] == "rintangan" and -0.8 < o["q"] - b["q"] < 1.2 and b["v0"] < o["v1"] and b["v1"] > o["v0"]
                                         for b in benda) or any(o["v0"] < v < o["v1"] and abs(q - o["q"]) < 1.2 for v, q in koin)
                o["hilang"] += lama * (0.1 if tutup else 1)
        habis = lambda o: 1.5 if o["jenis"] == "koin" else BELAKANG - panjang(o) - 0.05 - meleset(o, t)
        return [o for o in daftar + baru if o["hilang"] < 3 and o["q"] > habis(o) and not (o["n"] == 1 and t - o["t"] > 0.3)]

    def _periksa(self, t, kotor, p, malam=False):
        """Cocokkan ingatan dengan aspal yang terlihat: yang tempatnya sudah kosong dibuang, yang masih ada dipanjangkan.

        Tanpa ini kendaraan yang sudah lewat tetap dikira di samping kita, terutama selagi mengerem.
        """
        for o in self.benda:
            q0, q1, tengah = max(1.45, o["q"] + 0.05), max(1.9, o["q"] + 0.45), (o["v0"] + o["v1"]) / 2
            if o["q"] > 4.5 or o["q"] + panjang(o) < 1.45:
                continue
            kolom = np.abs(W - tengah) < 0.3 * (o["v1"] - o["v0"])
            boleh = kolom & (np.abs(np.abs(W) - 0.295) > 0.05) & (np.abs(W) < 0.8)
            if p is not None and q0 < 1000 / BADAN + 0.1:
                boleh &= np.abs(W - p) > 0.22
            if boleh.sum() < 0.6 * kolom.sum():
                continue
            isi = float(kotor[(Q >= q0) & (Q <= q1)][:, boleh].mean())
            if isi > 0.1:
                o["kosong"] = None
                if isi > 0.3 and o["n"] > 2:                    # tempatnya masih terisi: jangan dilupakan
                    o["hilang"] = 0
                    if o["jenis"] == "kendaraan" and o["q"] > 1.9:
                        o["t"] = max(o["t"], t - 0.5)
                if isi > 0.45 and o["jenis"] == "kendaraan" and o["q"] < 1.45 and "habis" not in o:
                    o["ekor"] = max(o.get("ekor", 0), min(4.0, 1.65 + 0.15 * (self.v - o["u"]) - o["q"]))
            elif malam and o["jenis"] == "kendaraan" and o["n"] > 5:
                continue                    # badan mobil gelap nyaris sewarna aspal malam: percaya panjang dan lajunya saja
            elif o.get("kosong") is None:
                o["kosong"] = t
            elif o["q"] < 1.7:
                if t - o["kosong"] > 0.06:
                    o.setdefault("habis", max(0.0, 1.55 - o["q"]))
            elif t - o["kosong"] > 0.2:
                o["hilang"] = 9
        self.benda = [o for o in self.benda if o["hilang"] < 9]
        urut = sorted(self.benda, key=lambda o: -o["n"])            # satu benda jangan diingat dua kali
        self.benda = [o for i, o in enumerate(urut) if not any(
            b["jenis"] == o["jenis"] and abs(b["q"] - o["q"]) < 0.5 and
            min(b["v1"], o["v1"]) - max(b["v0"], o["v0"]) > 0.6 * (o["v1"] - o["v0"]) for b in urut[:i])]

    def _duga(self, t, c):
        """Lubang dan polisi tidur sering dua lajur sekaligus. Kalau lajur sebelahnya tertutup kendaraan, anggap mungkin ada juga."""
        nyata = [o for o in self.benda if o["jenis"] == "rintangan" and "duga" not in o and o["n"] > 1 and 2.2 < o["q"] < 7]
        for o in nyata:
            baris = [b for b in self.benda if b["jenis"] == "rintangan" and abs(b["q"] - o["q"]) < 0.8]
            isi = {min(range(3), key=lambda i: abs(LAJUR[i] - (b["v0"] + b["v1"]) / 2)) for b in baris}
            if len(isi) > 1:                # selalu ada satu lajur yang kosong
                continue
            for i in {0, 1, 2} - isi:
                x0, x1 = (LAJUR[i] - 0.15 + c) / o["q"], (LAJUR[i] + 0.15 + c) / o["q"]
                if any(b["jenis"] == "kendaraan" and b["n"] > 2 and b["q"] + 0.2 < o["q"] < (2.3 if panjang(b) > 2 else 1.5) * max(1.45, b["q"]) and
                       (b["v0"] + c) / max(1.45, b["q"]) < x0 and (b["v1"] + c) / max(1.45, b["q"]) > x1 for b in self.benda):
                    self.benda.append({"jenis": "rintangan", "v0": LAJUR[i] - 0.33, "v1": LAJUR[i] + 0.33, "q": o["q"], "u": 0.0, "pasti": True,
                                       "t": t, "n": 2, "hilang": 0, "catat": [], "duga": True})
                    break

    def isi(self, t, benda, koin, c=0.0, rem=False, p=None, kotor=None, malam=False):
        self.maju(t, rem)
        self.koin = self._cocok(self.koin, [{"jenis": "koin", "v": v, "q": q} for v, q in koin], t, benda, c)
        self.benda = self._cocok(self.benda, benda, t, benda, c, p, koin)
        # Benda bergerak yang terlihat di tempat koin berarti memang kendaraan.
        self.koin = [k for k in self.koin if not any(
            o["jenis"] == "kendaraan" and o["n"] > 1 and not diam(o) and o["v0"] - 0.05 < k["v"] < o["v1"] + 0.05 and -0.5 < k["q"] / LAYANG - o["q"] < 0.9
            for o in self.benda)]
        self._duga(t, c)
        self.t_isi = t
        if kotor is not None:
            self._periksa(t, kotor, p, malam)


class Letak:
    """Letak samping motor, dari gerak kamera dan perintah yang sudah dikirim (saringan Kalman).

    Kameranya selalu menyusul motor, dan geserannya terbaca teliti dari garis jalan. Gambar motornya sendiri
    berubah-ubah (penumpang, muatan, gelap), jadi cuma dipakai kalau cocok. Telat dari perintah sampai terlihat
    di gambar beda tiap HP: beberapa dugaan dijalankan bersamaan, yang ramalannya paling tepat yang dipakai.
    """
    DUGAAN = tuple(np.arange(0.0, 0.301, 0.03))

    def __init__(self, telat):
        self.salah = np.array([4 * abs(d - telat) for d in self.DUGAAN])
        self.x = self.t = None

    @property
    def telat(self):
        return float(self.DUGAAN[int(self.salah.argmin())])

    @property
    def p(self):
        return float(self.x[int(self.salah.argmin()), 0])

    def isi(self, t, c, setir):
        n = len(self.DUGAAN)
        if self.x is None or not 0 < t - self.t < 0.6:
            self.x = np.tile((min(0.66, max(-0.66, -c / IKUT)), c), (n, 1)).astype(float)
            self.k = np.tile(((0.1, 0.0), (0.0, 0.0004)), (n, 1, 1)).astype(float)
            self.t = t
            return
        dt = t - self.t
        a = np.exp(-KAMERA * dt)
        b = -IKUT * (1 - a)
        maju = np.array(((1, 0), (b, a)))
        for i, d in enumerate(self.DUGAAN):
            u = setir.geseran(self.t, t, d)
            p, k = self.x[i]
            self.x[i] = min(0.68, max(-0.68, p + u)), a * k + b * (p + u / 2)
            s = maju @ self.k[i] @ maju.T + np.diag((0.012 ** 2 + (0.2 * u) ** 2, 0.002 ** 2))
            e, v = c - self.x[i, 1], s[1, 1] + 0.005 ** 2
            self.salah[i] = 0.985 * self.salah[i] + min(16.0, e * e / v) * (0.2 + min(0.8, 5 * abs(u)))
            g = s[:, 1] / v
            self.x[i] += g * e
            self.x[i, 0] = min(0.68, max(-0.68, self.x[i, 0]))
            self.k[i] = s - np.outer(g, s[1])
        self.t = t

    def cocokkan(self, terlihat):
        """Letak yang terbaca dari gambar motornya, kalau tidak jauh dari perkiraan."""
        for i in range(len(self.x)):
            e, v = terlihat - self.x[i, 0], self.k[i, 0, 0] + 0.08 ** 2
            if e * e < 4 * v:
                g = self.k[i, :, 0] / v
                self.x[i] += g * e
                self.k[i] = self.k[i] - np.outer(g, self.k[i, 0])


DETIK = 4.0                                 # sejauh ini rencananya ke depan
ONGKOS_REM = 2.0, 8.0                       # sekali injak, dan tiap detik diinjak
LAWAN, LAWAN_MULAI = 4.0, 0.7                # ongkos tiap detik di lajur kanan, sejauh yang belum kelihatan
NGEBUT = 8.0                                # ongkos tiap detik melaju penuh selagi waktunya longgar dan jalannya ramai
SEBELAH = 0.5                               # ongkos berdampingan dengan kendaraan searah, tiap langkah
TERJEPIT = 4.0                              # tambahan ongkos di lajur kanan selagi lajur tengahnya terisi, tiap langkah
TEKAN, SETIA, GESER = 5.0, 2.0, 0.05         # ongkos mulai memencet joystick, tambahannya kalau berbalik arah, dan tiap langkah menyamping
ARAH = 0, 1, -1
MATI, EKOR = 0.12, 0.05
TENGAH = 2.0                                # ongkos tiap detik di antara dua lajur
REDAM = 0.5                                 # lubang sambil direm
LETAK = np.arange(-6, 7) * 0.105            # pilihan letak samping, satu langkah = 0,05 detik joystick penuh
LANGKAH = 0.105 / SAMPING
# Pilihan mengerem: (mulai, lama) dalam detik. Yang mulainya 0 berarti rem diinjak sekarang.
REM_PILIHAN = ((0, 0), (0, 0.2), (0, 0.45), (0, 0.8), (0, 1.3), (0, 2.0), (0, 3.0), (0, 9.0), (0.25, 0.4), (0.25, 1.0), (0.6, 0.4), (0.6, 1.0),
               (0.6, 2.0), (1.0, 1.0), (1.4, 0.8), (1.4, 2.0))


def _tempuh(jalur, rem, awal, n):
    """Jarak tempuh dan laju motor tiap langkah untuk semua pilihan rem: dua larik (pilihan, langkah)."""
    mulai, lama = np.array(REM_PILIHAN).T
    v, d = np.full(len(mulai), jalur.v), np.zeros(len(mulai))

    def maju(v, diinjak, dt):
        tuju = np.where(diinjak, jalur.penuh * REMAN, jalur.penuh)
        return np.where(tuju < v, np.maximum(tuju, v - PELAN * dt), np.minimum(tuju, v + CEPAT * dt))
    w = maju(v, rem, awal)                  # perintah baru belum berlaku
    d, v = d + (v + w) / 2 * awal, w
    D, V = [d], [v]
    for i in range(n):
        s = i * LANGKAH
        w = maju(v, (s >= mulai) & (s < mulai + lama), LANGKAH)
        d, v = d + (v + w) / 2 * LANGKAH, w
        D.append(d)
        V.append(v)
    return np.stack(D, 1), np.stack(V, 1)


def rencana(p, jalur, awal, rem=False, boleh_rem=True, arah=0, longgar=0.0):
    """(jalan terbaik [(waktu, letak)], injak rem sekarang?, bahaya) dari letak p, `awal` detik sesudah gambar diambil.

    Dicari bersamaan: ke mana menyamping dan kapan mengerem.
    arah: belokan yang sedang dijalankan (-1, 0, 1). Berbalik arah ada ongkosnya, supaya tidak bolak-balik karena derau.
    longgar: sisa waktu yang tidak terpakai, bagian dari waktu yang masih dibutuhkan. Makin longgar makin murah mengerem.
    """
    n = int(DETIK / LANGKAH)
    ramai = sum(1.8 < o["q"] < 7 for o in jalur.benda if o["n"] > 1)
    ngebut = NGEBUT * min(1.0, max(0.0, (longgar - 0.08) / 0.2)) * min(2, ramai)        # waktunya sisa: lebih baik pelan di jalan ramai
    t = awal + np.arange(n + 1) * LANGKAH
    D, V = _tempuh(jalur, rem, awal, n)
    i0 = int(np.abs(LETAK - p).argmin())
    letak = (LETAK + p - LETAK[i0]).clip(-0.66, 0.66)            # kisinya digeser supaya letak motor sekarang tepat
    m = len(letak)
    rugi = np.zeros((len(D), n + 1, m), np.float32)
    rugi += 0.001 * np.abs(letak)
    rugi += (LAWAN * LANGKAH * ((t > LAWAN_MULAI)[:, None] & (letak > 0.3)))[None]      # lajur kanan: lawan arah bisa muncul kapan saja
    rugi += TENGAH * LANGKAH * np.abs(letak[:, None] - np.array(LAJUR)).min(1)
    if ngebut:
        rugi += (ngebut * LANGKAH * V / jalur.penuh)[..., None]
    pasti = np.linspace(1, 0.7, n + 1)      # yang jauh waktunya belum tentu
    for o in jalur.benda:
        if o["n"] < 2 and o["q"] > 3.4 and o["jenis"] == "rintangan" and o["q"] > 7:
            continue
        lubang = o["jenis"] == "rintangan"
        sela = np.maximum(o["v0"] - letak, letak - o["v1"])         # negatif = di dalam benda
        berat, (batas, goyang) = BERAT[o["jenis"]], MEPET[o["jenis"]]
        rawan = 1 / (1 + np.exp((sela - batas) / goyang))           # peluang kena, karena letak motor bisa meleset
        rawan = (rawan - EKOR).clip(0)      # jarak yang sudah cukup aman tidak perlu dibetulkan lagi
        laju = (o["u"],) if o["pasti"] else laju_mungkin(o)
        for u in laju:
            q = o["q"] - D + u * t
            ujung = q + panjang(o)
            depan = DEPAN[o["jenis"]]
            kena = (q < depan) & (ujung > BELAKANG - meleset(o, jalur.t))
            ragu = np.minimum(RAGU * t, 0.6) if not lubang else 0       # makin jauh waktunya makin tidak pasti letaknya
            dekat = (q < depan + SELA[o["jenis"]][0] + ragu) & (ujung > BELAKANG - 0.2 - ragu)
            b = berat * pasti / len(laju) * percaya(o, jalur.t)
            if not lubang and DETIK_AMAN[1]:    # menyeberang mepet di belakang kendaraan: sekali ragu di tengah jalan, kena
                mepet = (q < depan + DETIK_AMAN[0] * (V - u).clip(0)) & (ujung > BELAKANG)
                rugi += (mepet * b * DETIK_AMAN[1])[..., None] * rawan
            if lubang:                      # dihitung per jarak, bukan per waktu; sambil pelan rusaknya kira-kira setengah
                b = b * V / jalur.penuh * np.where(V < 0.72 * jalur.penuh, REDAM, 1)
            if not lubang and o["u"] > 0:    # berdampingan menutup lajur itu: lebih baik cepat menyalip atau tunggu di belakang
                sebelah = (q < depan + 0.6) & (ujung > BELAKANG - 0.4)
                rugi += (SEBELAH / len(laju) * sebelah)[..., None]
                if o["v0"] < 0.2 and o["v1"] > -0.2:            # di lajur kanan tidak bisa kembali ke tengah kalau ada lawan arah
                    rugi += TERJEPIT * sebelah[..., None] * (letak > 0.3)
            rugi += ((kena + dekat * SELA[o["jenis"]][1]) * b)[..., None] * rawan
    baris = np.arange(len(D))
    for o in jalur.koin:
        i = (o["q"] - KOIN - D <= 0).argmax(1)                      # saat koinnya sampai di motor
        ada = (o["q"] - KOIN - D[:, -1] <= 0) & (o["q"] > KOIN)
        jarak = np.abs(letak - o["v"])
        untung = UNTUNG * (jarak < 0.12) + UNTUNG / 2 * ((jarak >= 0.12) & (jarak < 0.2))
        for s, b in ((0, 0.5), (1, 0.3), (2, 0.2)):
            rugi[baris, (i + s).clip(0, n)] -= (b * ada * (1 if o["n"] > 1 else 0.6))[:, None] * untung
    # Dihitung mundur dari ujung. Arah joystick ikut diingat, karena yang bikin patah-patah itu memencet dan berbalik terus.
    besar = np.float32(1e9)
    nilai = np.repeat(rugi[None, :, n], 3, 0)
    k = np.full((n, 3, len(D), m), besar, np.float32)           # ongkos dari tiap langkah kalau arah joysticknya ini
    for i in range(n - 1, -1, -1):
        geser = GESER + 0.004 * i           # lebih baik pindah lebih awal daripada mepet
        lurus, kanan, kiri = k[i]
        lurus[:] = nilai[0]
        kanan[:, :-1] = nilai[1, :, 1:] + geser
        kiri[:, 1:] = nilai[2, :, :-1] + geser
        np.minimum(lurus, np.minimum(kanan, kiri) + TEKAN, out=nilai[0])
        np.minimum(np.minimum(lurus, kanan), kiri + (TEKAN + SETIA), out=nilai[1])
        np.minimum(np.minimum(lurus, kiri), kanan + (TEKAN + SETIA), out=nilai[2])
        nilai += rugi[:, i]
    nilai = nilai[ARAH.index(arah)]
    lama = np.array([r[1] for r in REM_PILIHAN])
    if not boleh_rem:                       # waktunya hampir habis
        nilai[lama > 0] += TELAT                # tetap boleh, tapi cuma kalau tidak ada jalan lain selain menabrak
    ongkos = float(np.interp(longgar, (0.0, 0.1, 0.3), (ONGKOS_REM[1] * 1.5, ONGKOS_REM[1], 1.0)))
    akhir = nilai[:, i0] + np.where(lama > 0, ONGKOS_REM[0] + ongkos * lama, 0) - 1.0 * (rem & (np.array(REM_PILIHAN)[:, 0] == 0) & (lama > 0))
    r = int(akhir.argmin())
    jalan, j, z, bahaya = [(float(t[0]), float(letak[i0]))], i0, ARAH.index(arah), None
    for i in range(n + 1):
        if bahaya is None and rugi[r, i, j] >= 20:
            bahaya = i * LANGKAH            # jalan terbaiknya pun tetap kena
        if i < n:
            z = min(range(3), key=lambda y: k[i, y, r, j] + (0 if y in (z, 0) else TEKAN + SETIA * (z != 0)))
            j += ARAH[z]
            jalan.append((float(t[i + 1]), float(letak[j])))
    return jalan, bool(lama[r] > 0 and REM_PILIHAN[r][0] == 0), bahaya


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
        self.telat = self.TELAT             # yang terukur di perjalanan sebelumnya
        self.selesai = 0                    # perjalanan yang selesai sejak bensin terakhir terbaca

    def kenal(self, a):
        return self.m.bawaan.ada_judul(a, "ojek rem")

    @staticmethod
    def waktu(a):
        """Sisa waktu 0..1 dari batang oranye di atas."""
        r = a[102, 306:1826].astype(np.int16)
        return float(((r[:, 0] > 210) & (r[:, 1] > 120) & (r[:, 2] < 120)).sum()) / 1520

    def jarak(self, a):
        """Sisa jarak dalam km dari tulisan "2,4 km lagi" di kanan atas, None kalau tidak terbaca pasti."""
        r = a[232:278, 1880:2200].min(2)
        m = kotak(r > 0.72 * np.percentile(r, 99))
        bagian = [p[1:] for p in potongan(m) if p[2].sum() >= 12] if m is not None else []
        if not 7 <= len(bagian) <= 11:
            return None
        tinggi = max(k.shape[0] for _, k in bagian[:4])

        def angka(p):
            c, nilai, _ = Pembaca._paling_mirip(p[1], self.m.bawaan.kartun, 0.45)
            return c if nilai > 0.6 and c.isdigit() else "?"
        if bagian[1][1].shape[0] < 0.45 * tinggi and bagian[1][0] > 0.4 * tinggi:       # ada komanya
            s = angka(bagian[0]) + "." + angka(bagian[2])
            return None if "?" in s else float(s)
        s = "".join(angka(p) for p in bagian[:-6])          # "850 m lagi"; angka terakhirnya kadang menyatu dengan tetangganya
        return int(s) / 1000 if s.isdigit() and len(s) == 3 and s[2] == "0" and s != "100" else None

    def pilih_analog(self, a):
        """Kalau cara menyetirnya "Geser", ganti ke Analog: itu yang dipakai bot. True kalau ditekan."""
        warna = lambda x: a[392:398, x - 60:x - 50].astype(int).mean((0, 1)) @ (1, 1, -1)
        if warna(1163) > 340 and warna(1404) < 150:
            self.m.hp.ketuk(1404, 409)
            return True
        return False

    @staticmethod
    def berjalan(a):
        """Tombol jeda putih di kanan atas masih terang. Dipakai kalau tuas remnya sedang berubah bentuk,
        atau tulisan REM-nya tertutup titik sentuh. Gambar aliran agak buram, jadi tepinya tidak dituntut putih."""
        g = np.median(a[62:90, 2203:2212].min(2)), np.median(a[62:90, 2228:2236].min(2))
        g = min(g)
        sela = a[64:90, 2217:2221].astype(int).mean((0, 1))
        return bool(g > 200 and sela.max() < 110 and sela[2] > sela[0])

    def kerja(self, a):
        m, jam = self.m, self.m.jam
        m.status = "ngojol"
        m.iklan.kenal_game()
        setir, jalur, aspal = Setir(m.hp, jam), Jalur(), Ingatan()
        letak = Letak(self.telat)
        mulai, hilang, ditekan = None, 0, 0.0
        self.jejak, self.melawan, kamera, lantai = [], 0, [], []
        self.catat_waktu, self.km, self.lihat_km, self.tolak = [], None, 0.0, 0
        self.longgar, self.longgar_t = None, 0.0
        tip = 0.0                           # sampai kapan tulisan tip mungkin terlihat
        garis = []                          # [(waktu, garis putus-putus)]
        gambar, cara = 0, ""
        try:
            while m.jalan:
                a = m._frame(alir=True)
                if a is None or not (self.kenal(a) or mulai and self.berjalan(a)):
                    hilang += 1
                    setir.lepas()
                    if hilang >= 3:
                        break
                    continue
                kini = jam.time()
                hilang, m.terakhir, gambar, cara = 0, a, gambar + 1, m.hp.cara_lihat
                if m._dimatikan(self, a):   # dimatikan dari panel di tengah jalan
                    m.catat("auto ojek dimatikan, sekarang kamu yang nyetir")
                    mulai = None
                    break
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
                c, nilai = geseran(a, (kamera[-1][1], 0.1 + 1.2 * (t - kamera[-1][0])) if kamera and t - kamera[-1][0] < 0.25 else None)
                if nilai < 45:              # layarnya tertutup sesuatu
                    setir.lepas()
                    continue
                letak.isi(t, c, setir)
                terlihat = letak_motor(a, c, letak.p)
                if terlihat is not None:
                    letak.cocokkan(terlihat)
                p = letak.p
                kamera = [k for k in kamera if t - k[0] < 0.4] + [(t, c)]
                lama = next((k for k in reversed(kamera) if t - k[0] > 0.09), None)
                if lama:                    # letak motor dari gerak kameranya saja, tanpa ikut menghitung perintah
                    self._periksa_jari(setir, (t + lama[0]) / 2, -((c - lama[1]) / (t - lama[0]) / KAMERA + (c + lama[1]) / 2) / IKUT, letak.telat)
                dt = t - (jalur.t or t)
                jalur.maju(t, setir.rem)
                garis = [k for k in garis if t - k[0] < 0.28] + [(t, garis_putus(a, c), jalur.jarak)]
                # Dibandingkan dengan gambar 0,2 detik lalu: kalau terlalu rapat, derau sedikit saja sudah besar.
                lama = next((k for k in garis if t - k[0] > 0.09), None)
                if lama and kini - mulai > 1.2:
                    kira = (jalur.jarak - lama[2]) / (t - lama[0])
                    laju = laju_garis(lama[1], garis[-1][1], t - lama[0], kira)
                    if laju:
                        jalur.betulkan(laju, kira, dt, setir.rem)
                aspal.saat = t
                jalur.catat_tip(t, p, c)
                if any(k["q"] < 2.7 and abs(k["v"] - p) < 0.3 for k in jalur.koin):
                    tip = t + 1.5
                benda, koin = lihat(a, c, p, aspal, kini - mulai < 1.1, lantai, t < tip)
                jalur.isi(t, benda, koin, c, setir.rem, p, *lantai)
                self._setir(setir, jalur, p, t, sisa, letak.telat, self._longgar(a, t, sisa, jalur))
        finally:
            setir.lepas()
            m.hp.layar_selesai()
        if mulai is not None and jam.time() - mulai > 5:
            lama = jam.time() - mulai
            self.selesai += 1
            if letak.x is not None:
                self.telat = letak.telat
            m.catat(f"ngojol selesai dalam {lama:.0f} detik ({gambar / lama:.0f} gambar per detik lewat {cara}, sentuhan {m.hp.siap_jari()}, telat {1000 * self.telat:.0f} ms)")

    def _longgar(self, a, t, sisa, jalur):
        """Sisa waktu yang tidak terpakai kalau mulai sekarang melaju penuh, dibanding waktu yang masih dibutuhkan."""
        self.catat_waktu = (self.catat_waktu + [(t, sisa)])[-400:]
        t0, w0 = self.catat_waktu[0]
        if t > self.lihat_km:
            self.lihat_km = t + 0.5
            km = self.jarak(a)
            kira = self.km and self.km[0] - (jalur.jarak - self.km[1]) / Q_KM
            self.tolak = 0 if km is None or kira is None or -0.3 < km - kira < 0.15 else self.tolak + 1
            if km is not None and self.tolak in (0, 3):
                # Angkanya dibulatkan, jadi hitungan sendiri yang dipakai selama masih cocok dengan pembulatannya.
                tepat = km if kira is None or self.tolak else min(km + 0.05, max(km - 0.05, kira))
                self.km, self.tolak = (tepat, jalur.jarak), 0
        if self.km is None or t - t0 < 2 or w0 - sisa < 0.02:
            return 0.0
        butuh = max(1.0, (self.km[0] + 0.05) * Q_KM - (jalur.jarak - self.km[1])) / jalur.penuh
        # Menjelang sampai cadangannya ikut menyusut, supaya bot tidak memaksa menyalip padahal waktunya cukup.
        punya = sisa * (t - t0) / (w0 - sisa) - min(CADANGAN, 0.8 + 0.25 * butuh)
        longgar = (punya - butuh) / butuh
        if self.longgar is None:
            self.longgar = longgar
        # Pelan-pelan: kalau loncat-loncat, rencananya ikut plin-plan di tengah jalan.
        self.longgar += min(1.0, (t - self.longgar_t) / 1.2) * (longgar - self.longgar)
        self.longgar_t = t
        return self.longgar

    def _setir(self, setir, jalur, p, t, sisa, telat, longgar):
        awal = max(0.02, self.m.jam.time() - t + telat)
        kini = min(0.66, max(-0.66, p + setir.geseran(t, t + awal, telat)))
        jalan, rem, bahaya = rencana(kini, jalur, awal, setir.rem, sisa > 0.05, setir.arah, longgar)
        setir.injak(rem)
        v = [q for _, q in jalan]
        beda = np.diff(v)
        arah = 1 if beda[0] > 1e-6 else -1 if beda[0] < -1e-6 else 0
        i = 0
        while arah and i < len(beda) and beda[i] * arah > 1e-6:
            i += 1
        jauh = (v[i] - kini) * arah
        if jauh < (0.05 if arah == setir.arah else MATI):       # jangan menyentil-nyentil joystick untuk geseran sekecil ini
            arah = 0
        if not arah and setir.arah and bahaya is None:
            return                          # belokan yang tadi biar selesai sendiri menurut waktunya
        setir.belok(arah, max(0.0, jauh) / SAMPING)

    def _periksa_jari(self, setir, t, k, telat):
        """Sudah belok beberapa kali tapi motornya tidak ikut bergeser: cara menyentuhnya diganti."""
        if self.jejak is None:
            return
        self.jejak = [j for j in self.jejak if t - j[0] < 0.75] + [(t, k)]
        t0, k0 = self.jejak[0]
        d = setir.geseran(t0, t, telat)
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


class OjekHP:
    """Aplikasi OjekKampung di HP: isi bensin kalau tangkinya kosong. Ordernya tetap pemain yang pilih."""
    nama = "aplikasi ojek"
    KIRI, KANAN = 940, 1445

    def __init__(self, mesin):
        self.m = mesin
        self.sisa = None                    # isi tangki yang terakhir terbaca
        self.lagi, self.gagal, self.digulung = 0.0, 0, None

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
        m.status = "aplikasi ojek: kamu yang pilih order"
        b = self.bensin(a)
        if b:
            if self.sisa != b[0]:
                m.catat(f"bensin ojek cukup untuk {b[0]} order")
            self.sisa, m.ojek.selesai, self.digulung = b[0], 0, None
        if not m.cfg["isi_bensin"] or kini < self.lagi:
            m.jam.sleep(0.4)
            return
        if b and b[0] == 0 and b[1]:
            return self.beli(b[1])
        # Kartu bensinnya tergulung ke atas: dilihat sekali kalau menurut hitungan sudah habis.
        habis = self.sisa is not None and self.sisa - m.ojek.selesai <= 0
        if b is None and habis and self.digulung != m.ojek.selesai:
            self.digulung = m.ojek.selesai
            for _ in range(14):             # daftarnya bisa panjang: sampai kartunya kelihatan
                m.hp.seret(1200, 380, 1200, 820, 250)
                m.jam.sleep(0.3)
                a = m._frame()
                if a is None or not self.kenal(a) or self.bensin(a):
                    break
            m.jam.sleep(0.5)
            return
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
