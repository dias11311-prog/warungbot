"""Angkut Material Mang Ujang: jatuhkan sak semen tepat di tengah gerobak.

Dari rekaman (piksel 2400x1080): sak berayun lurus bolak-balik di x 571..1831 dengan laju tetap,
880 piksel/detik lalu tambah 45 tiap sak yang masuk. Setelah layar diketuk ia jatuh tegak lurus.
Begitu mendarat, sak berikutnya mulai dari x yang sama dan meneruskan arah yang sama, jadi kapan ia
kembali lewat di atas gerobak sudah bisa dihitung sejak ketukan sebelumnya: tiap lintasan dipakai,
dari kanan maupun dari kiri. Gerobak selalu berhenti di tengah x 1200; enam sak = penuh, dan gerobak
gantinya sudah siap 0,5 detik kemudian. Sak yang menumpuk terlalu miring ambruk (-2).

Ketukan sampai ke game terlambat sekian milidetik, beda tiap HP. Telatnya diukur dari tempat sak
mendarat, lalu dipakai (dan disimpan) untuk ketukan berikutnya.
"""
import json
import os

import numpy as np

from sampingan import Lomba, iris

KIRI, KANAN, TENGAH = 571, 1831, 1203
LEBAR_CAP = 136                         # lebar label biru "SEMEN"
Y_GANTUNG = (424, 444)
Y_GANTUNG_BARU, LEBAR_CAP_BARU = (440, 462), 129    # tampilan baru: sak lebih rendah dan ikut miring
LAJU, TAMBAH = 880.0, 45.0              # laju awal dan tambahannya tiap sak
JATUH = (0.26, 0.13)                    # lama jatuh ke gerobak kosong; tiap sak di bawahnya memendekkan 13%
PETAK = [(424, 464, 480, 1920), (460, 900, 780, 1640), (884, 896, 960, 1024)]     # yang dibaca modul ini
TEBAKAN = (0.2, 0.0, 0.4, -0.2)         # telat awal, dalam detik, sebelum pernah terukur


def biru(r):
    return (r[..., 2] > 125) & (r[..., 0] < 70) & (r[..., 1] < 120) & (r[..., 2] - r[..., 0] > 70)


def gantung(a, baru=False):
    """x tengah sak yang masih tergantung, atau None. baru: tampilan game sejak akhir Desember."""
    y, lebar, beda, tebal = (Y_GANTUNG_BARU, LEBAR_CAP_BARU, 12, 6) if baru else (Y_GANTUNG, LEBAR_CAP, 10, 4)
    k = np.flatnonzero(biru(iris(a, 480, y[0], 1920, y[1])).sum(0) >= tebal)
    if len(k) < 40 or abs(k[-1] - k[0] + 1 - lebar) > beda:
        return None
    return 480 + (k[0] + k[-1]) / 2


def jatuhan(a):
    """Label sak di bawah gantungan (jatuh atau bertumpuk), paling atas dulu: [(x, y)]."""
    m = biru(iris(a, 780, 460, 1640, 900)[::2, ::2])
    hasil, sisa = [], m.copy()
    for y in range(0, m.shape[0] - 6):
        if sisa[y].sum() < 20:
            continue
        # Label bisa miring sedikit: kumpulkan setinggi satu label dari baris pertama yang terisi.
        pita = sisa[y:y + 16]
        k = np.flatnonzero(pita.any(0))
        if abs(k[-1] - k[0] + 1 - LEBAR_CAP / 2) <= 10:
            hasil.append((780 + float(k[0] + k[-1]), 460 + 2 * y + 13))
        sisa[y:y + 16] = False
    return hasil


def ada_gerobak(a):
    """Gerobak sudah berhenti di tempatnya: ujung kirinya papan, di luarnya tanah."""
    papan, tanah = (iris(a, x, 886, x + 14, 894).reshape(-1, 3).mean(0) for x in (1006, 964))
    return bool(papan[0] - papan[2] > 55 and papan[1] < 115 and tanah[1] > 118)


def lipat(u):
    """Jarak tempuh sejak x=KIRI ke arah kanan -> letak x."""
    p = KANAN - KIRI
    u = np.mod(u, 2 * p)
    return KIRI + np.where(u > p, 2 * p - u, u)


def meleset(t, x, t0, u0, v):
    """Seberapa jauh x yang terlihat pada t dari ramalannya, searah jalannya sak."""
    p, u = KANAN - KIRI, u0 + v * (t - t0)
    return min((((s - u + p) % (2 * p)) - p for s in (x - KIRI, KIRI - x)), key=abs)


def luruskan(lihat, t0, u0, v0):
    """Betulkan ramalan (jarak tempuh u0 dan laju v0 pada t0) dengan [(waktu, x)] yang terlihat.

    Hasil: (u, laju) pada t0, atau None kalau yang terlihat jauh dari ramalannya.
    """
    w = np.array([t - t0 for t, _ in lihat])
    beda = np.array([meleset(t, x, t0, u0, v0) for t, x in lihat])
    if np.abs(np.median(beda)) > 260:
        return None
    # Kuadrat terkecil dengan modal ramalan: letak boleh meleset 120 piksel, laju 25, bacaan 14.
    a = np.stack([np.ones_like(w), w], 1)
    n = a.T @ a / 14 ** 2 + np.diag([1 / 120 ** 2, 1 / 25 ** 2])
    geser, laju = np.linalg.solve(n, a.T @ beda / 14 ** 2)
    if np.abs(beda - a @ (geser, laju)).max() > 90:
        return None
    return u0 + float(geser), v0 + float(laju)


def cocokkan(lihat, v0):
    """Laju dan fase ayunan dari [(waktu, x)]. Hasil: (laju, jarak pada waktu terakhir, galat)."""
    t = np.array([w for w, _ in lihat]) - lihat[-1][0]
    x = np.array([p for _, p in lihat])
    v = np.arange(max(600, v0 * 0.75), v0 * 1.35, 8.0)[:, None, None]
    p = KANAN - KIRI
    d = x[-1] - KIRI
    # Titik terakhir bisa sedang ke kanan atau ke kiri, dan pembacaannya boleh meleset sedikit.
    u = np.concatenate([d + np.arange(-60, 61, 4), 2 * p - d + np.arange(-60, 61, 4)])[None, :, None]
    galat = np.sqrt(np.mean((lipat(u + v * t[None, None, :]) - x) ** 2, 2))
    nilai = galat + 8 * np.abs(v[..., 0] / v0 - 1) / 0.1
    i, j = np.unravel_index(nilai.argmin(), nilai.shape)
    return float(v[i, 0, 0]), float(u[0, j, 0]), float(galat[i, j])


class Angkut(Lomba):
    judul = ("angkut",)

    def __init__(self, mesin):
        super().__init__(mesin)
        self.berkas = os.path.join(mesin.folder, "angkut.json")
        self.kapan, self.lihat = -1e9, []   # terakhir bekerja; [(waktu, x)] sak yang sedang berayun
        self.dasar = self.ramalan = None    # (waktu, jarak tempuh, laju): sebelum dan sesudah dibetulkan
        self.jatuh, self.siap, self.salah = None, 0.0, 0     # sak yang baru dilepas, belum terlihat mendarat
        self.pasti = self.penuh = False     # ramalannya sudah dicocokkan ke layar; gerobaknya sedang berganti
        self.alir = False                   # gambarnya dari aliran, bukan screencap
        self.kilat, self.mandek = None, 0   # ketukan langsung ke layar sentuh; None = belum dicoba
        self._telat_awal()

    @staticmethod
    def sasaran(tumpuk):
        """Selalu tengah gerobak, supaya lurus; kecuali sak paling atas terlanjur jauh dan tidak akan tertapak."""
        if not tumpuk:
            return TENGAH
        atas = tumpuk[0][0]
        return min(atas + 60, max(atas - 60, TENGAH))

    def _telat_awal(self):
        """Muat telat yang dihafal untuk cara mengetuk yang sekarang dipakai."""
        biasa = "kilat" if self.kilat else "biasa"
        self.kunci = biasa + (" alir" if self.alir else "")     # umur gambarnya beda, jadi telat yang terukur juga beda
        self.catatan = []
        try:
            with open(self.berkas) as f:
                d = json.load(f)
            v = d.get(self.kunci) or d[biasa][-1:]
            self.catatan = [min(0.8, max(-0.5, float(t))) for t in (v if isinstance(v, list) else [v])][-7:]
        except (OSError, ValueError, KeyError, TypeError):
            pass
        self.terukur = bool(self.catatan)
        self.telat = float(np.median(self.catatan)) if self.catatan else 0.0 if self.kilat else TEBAKAN[0]

    def _simpan(self):
        try:
            with open(self.berkas) as f:
                d = json.load(f)
        except (OSError, ValueError):
            d = {}
        d = d if isinstance(d, dict) else {}
        d[self.kunci] = [round(t, 4) for t in self.catatan]
        try:
            with open(self.berkas, "w") as f:
                json.dump(d, f)
        except OSError:
            pass

    def _ketuk(self):
        if self.kilat and self.m.hp.ketuk_kilat():
            return
        self.m.hp.ketuk(1200, 640)

    def kerja(self, a):
        """Main terus sampai minigame-nya lewat: tiap gambar dipakai, tidak ada yang dihitung ulang dari nol."""
        try:
            self._main(a)
        finally:
            self.m.hp.layar_selesai()

    def _main(self, a):
        m, jam = self.m, self.m.jam
        m.status = "kerja sampingan: angkut material"
        if self.kilat is None:
            self.kilat = bool(m.hp.siap_kilat())
            self._telat_awal()
        mulai = jam.time()
        if mulai - self.kapan > 1.5:
            self.ramalan, self.lihat, self.jatuh = None, [], None
            self.pasti = self.penuh = False
        putar, akhir, jeda, self.cek = 0.3, None, 0, 0.0
        while m.jalan and jam.time() - mulai < 45:
            t = self.kapan = jam.time()
            putar = max(t - akhir, 0.7 * putar) if akhir else putar
            akhir = t
            if t > self.cek + 0.5:
                self.cek = t
                if self.cukup(a):
                    return
            a = m._frame(PETAK, alir=True)
            alir = m.hp.cara_lihat == "aliran"
            if a is None or m._dimatikan(self, a):
                return
            if alir != self.alir:
                self.alir = alir
                self._telat_awal()
            lama = jam.time() - t
            t = m.hp.saat_gambar
            if not alir:
                t += 0.4 * (jam.time() - t)     # gambarnya diambil di tengah-tengah proses itu
            x, sak = gantung(a, bool(m.hp.baru)), jatuhan(a)
            if x is None and not self.kenal(a):
                return
            if self.jatuh:
                self._mendarat(t, x, sak)
            if x is None:
                if not self.jatuh and not self.pasti:
                    self.lihat, jeda = [], jeda + 1
                    if jeda > 8:
                        return
                    jam.sleep(0.03)
            elif not self.jatuh or t > self.ramalan[0]:     # kalau belum: masih sak yang tadi
                jeda, self.lihat = 0, (self.lihat + [(t, x)])[-9:]
                self.pasti = self._hitung(a, lama)
            if not self.pasti:
                continue
            tumpuk = [p for p in sak if p[1] > 535]
            if t < self.siap + 0.7 and self.penuh:
                tumpuk = []                 # yang terlihat masih gerobak penuh; gantinya datang duluan
            elif not ada_gerobak(a) or any(abs(x - TENGAH) > 190 for x, _ in tumpuk):
                continue
            t0, u0, v = self.ramalan
            tuju, p, kini = self.sasaran(tumpuk), KANAN - KIRI, jam.time()
            # Kapan harus mengetuk supaya jatuh di sasaran; dua arah. Telat 0,02 detik masih kena tengah.
            dari = max(kini - 0.02, self.siap - self.telat)
            u = u0 + v * (dari + self.telat - t0)
            tekan = dari + min((s - u) % (2 * p) for s in (tuju - KIRI, KIRI - tuju)) / v
            if tekan - kini > putar + 0.06:
                continue                    # masih sempat melihat sekali lagi, supaya lebih tepat
            jam.sleep(max(0, tekan - kini))
            tekan = jam.time()
            self._ketuk()
            self._lepas(tekan, tumpuk)

    def _hitung(self, a, lama):
        """Perbarui ramalan dari yang terlihat. False kalau belum cukup."""
        if self.ramalan:
            hasil = luruskan(self.lihat, *self.dasar)
            if hasil:
                t0 = self.dasar[0]
                self.ramalan = (t0, *hasil)
                self.salah = 0
                return True
            self.lihat = self.lihat[-1:]
            self.salah += 1
            if self.salah >= 2:             # ramalannya memang salah: mulai dari nol
                self.ramalan = self.jatuh = None
            return False
        if len(self.lihat) < (2 if lama > 0.22 else 3) or self.alir and self.lihat[-1][0] - self.lihat[0][0] < 0.12:
            return False
        s = self.skor(a)
        biasa = LAJU + TAMBAH * min(s[0] if s else 0, 25)
        _, u, galat = cocokkan(self.lihat, biasa)
        if galat > 45:
            self.lihat = self.lihat[-2:]
            return False
        # Dari dua-tiga gambar lajunya cuma kira-kira; angka dari rekaman lebih bisa dipegang.
        self.dasar = t0, _, _ = self.lihat[-1][0], u, biasa
        self.ramalan = (t0, *(luruskan(self.lihat, *self.dasar) or (u, biasa)))
        self.salah, self.siap = 0, 0.0
        return True

    def _lepas(self, tekan, tumpuk):
        """Sak dilepas: sak berikutnya mulai dari x itu, ke arah yang sama, begitu yang ini mendarat."""
        t0, u0, v = self.ramalan
        lepas = tekan + self.telat
        darat = lepas + JATUH[0] * (1 - JATUH[1] * len(tumpuk))
        self.jatuh = {"tekan": tekan, "dasar": (t0, u0, v), "darat": darat, "buta": not self.lihat, "batas": tumpuk[0][1] - 30 if tumpuk else 900}
        self.dasar = self.ramalan = (darat, u0 + v * (lepas - t0), v + TAMBAH)
        self.penuh, self.pasti = len(tumpuk) >= 5, False
        self.lihat, self.siap, self.salah = [], darat + (0.55 if self.penuh else 0.2), 0

    def _mendarat(self, t, x, sak):
        """Lihat sak tadi jatuh di mana, lalu betulkan perkiraan telatnya."""
        j, m = self.jatuh, self.m
        baru = [p for p in sak if p[1] < j["batas"]]
        t0, u0, v = j["dasar"]
        if not baru:
            if t < j["darat"] + 0.35:
                return
            self.jatuh = None
            if x is not None and abs(meleset(t, x, t0, u0, v)) + 60 < abs(meleset(t, x, *self.dasar)):
                # Saknya tetap berayun seperti tadi: ketukannya tidak sampai.
                self.dasar = self.ramalan = (t0, u0, v)
                self.lihat, self.siap = [], 0.0
                self.mandek += 1
                if self.kilat and self.mandek >= 2:
                    m.catat("ketukan langsung tidak sampai ke game, kembali ke cara biasa", True)
                    self.kilat = False
                    self._telat_awal()
            elif not self.terukur and not self.kilat:       # meleset jauh dan tidak terlihat: coba tebakan lain
                self.telat = TEBAKAN[(TEBAKAN.index(self.telat) + 1) % len(TEBAKAN)]
            return
        # Kapan ayunan melewati x itu? Pilih yang paling dekat dengan perkiraan sekarang.
        beda = meleset(j["tekan"] + self.telat, baru[0][0], t0, u0, v)
        telat = self.telat + beda / v
        if self.penuh and t > j["darat"] + 0.05:
            pass                            # gerobaknya sudah bergerak, letaknya tidak bisa dipakai mengukur
        elif -0.5 <= telat <= 0.8:
            self.mandek = 0
            m.catat(f"semen jatuh {baru[0][0] - TENGAH:+.0f} piksel dari tengah")
            # Nilai tengah beberapa sak terakhir: satu ketukan yang telat sendiri tidak ikut menggeser yang lain.
            self.catatan = (self.catatan + [telat])[-7:]
            self.telat, self.terukur = float(np.median(self.catatan)), True
            self._simpan()
            # Sak berikutnya mulai dari tempat jatuh yang sebenarnya, bukan dari yang diramalkan.
            d0, u, laju = self.dasar
            # Yang dilepas cuma dari ramalan lalu meleset: sebagian salahnya di perkiraan laju.
            self.dasar = (d0 + beda / v, u + beda, laju + (min(20, max(-20, 0.3 * beda)) if j["buta"] else 0))
            if not self.lihat:
                self.ramalan = self.dasar
            self.pasti = abs(beda) < 50     # cukup untuk melepas lagi walau saknya belum sempat terlihat
        self.jatuh = None
