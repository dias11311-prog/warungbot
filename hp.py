"""Akses HP lewat root: ambil gambar layar, ketuk, notifikasi, tombol volume."""
import fcntl
import os
import re
import select
import struct
import subprocess
import sys
import threading
import time
import zlib

import numpy as np

# LD_PRELOAD bawaan Termux bikin program sistem Android gagal jalan.
LINGKUNGAN = {k: v for k, v in os.environ.items() if k not in ("LD_PRELOAD", "LD_LIBRARY_PATH")}


class HPError(Exception):
    pass


def su(perintah, masukan=None, batas=10):
    try:
        r = subprocess.run(["su", "-c", "PATH=/system/bin:/system/xbin:$PATH; " + perintah],
                           input=masukan, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           env=LINGKUNGAN, timeout=batas)
    except FileNotFoundError:
        raise HPError("perintah 'su' tidak ada. HP belum root, atau aplikasi ini belum diizinkan.")
    except subprocess.TimeoutExpired:
        raise HPError("perintah root macet: " + perintah[:40])
    if r.returncode and not r.stdout:
        raise HPError(r.stderr.decode(errors="replace").strip()[:200] or "perintah root gagal")
    return r.stdout


class Cangkang:
    """Satu shell root yang dibiarkan terbuka, supaya tidak menunggu `su` tiap perintah."""

    def __init__(self):
        self.p = None
        self.kunci = threading.Lock()

    def _tutup(self):
        if self.p:
            self.p.kill()
            self.p.wait()
            self.p = None

    def jalankan(self, perintah, ukuran=None, batas=8):
        """Hasil perintah: tepat `ukuran` byte, atau sampai penanda selesai kalau None."""
        akhir = b"@@SELESAI@@\n"
        with self.kunci:
            try:
                if self.p is None or self.p.poll() is not None:
                    self._tutup()
                    self.p = subprocess.Popen(["su"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                              stderr=subprocess.DEVNULL, env=LINGKUNGAN, bufsize=0)
                    self.p.stdin.write(b"PATH=/system/bin:/system/xbin:$PATH\n")
                self.p.stdin.write(perintah.encode() + (b"\n" if ukuran else b"\necho @@SELESAI@@\n"))
                d, habis = bytearray(), time.time() + batas
                while len(d) < ukuran if ukuran else not d.endswith(akhir):
                    if not select.select([self.p.stdout], [], [], max(0, habis - time.time()))[0]:
                        raise OSError("tidak menjawab")
                    b = os.read(self.p.stdout.fileno(), 1 << 20)
                    if not b:
                        raise OSError("tertutup")
                    d += b
                if ukuran and len(d) != ukuran:
                    raise OSError("ukuran berubah")
                return bytes(d) if ukuran else bytes(d[:-len(akhir)])
            except OSError as e:
                self._tutup()
                raise HPError("shell root: " + str(e))


def urai_fokus(s):
    """(paket, activity) dari keluaran dumpsys window. Jendela lebih dulu, lalu aplikasinya."""
    for kunci in ("mCurrentFocus", "mFocusedApp"):
        for b in s.splitlines():
            c = re.search(r"([\w.]+)/([\w.$]+)", b) if kunci in b else None
            if c:
                return c[1], c[1] + c[2] if c[2].startswith(".") else c[2]
    return None


def png(a):
    t, l = a.shape[:2]
    baris = np.zeros((t, l * 3 + 1), np.uint8)
    baris[:, 1:] = a[:, :, :3].reshape(t, -1)
    blok = lambda n, d: struct.pack(">I", len(d)) + n + d + struct.pack(">I", zlib.crc32(n + d))
    return b"\x89PNG\r\n\x1a\n" + blok(b"IHDR", struct.pack(">IIBBBBB", l, t, 8, 2, 0, 0, 0)) + \
        blok(b"IDAT", zlib.compress(baris.tobytes(), 2)) + blok(b"IEND", b"")


def dalam(x, y):
    """Titik usapan dijauhkan dari tepi layar: di sana Android membacanya sebagai Home, Kembali, atau tirai."""
    return min(max(int(x), 110), 2290), min(max(int(y), 50), 1000)


def cari_sentuh(daftar):
    """Layar sentuh dari keluaran `getevent -lp`: {"alat", "x", "y", "slot", "punya"}, atau None."""
    calon = []
    for b in re.split(r"(?=add device)", daftar):
        alat = re.search(r"(/dev/input/event\d+)", b)
        maks = {n: int(v) for n, v in re.findall(r"(ABS_MT_\w+)\s*:.*?max (\d+)", b)}
        if alat and "BTN_TOUCH" in b and {"ABS_MT_POSITION_X", "ABS_MT_POSITION_Y", "ABS_MT_TRACKING_ID",
                                          "ABS_MT_SLOT"} <= set(maks) and maks["ABS_MT_POSITION_X"] > 100:
            calon.append(("INPUT_PROP_DIRECT" in b, {
                "alat": alat[1], "x": maks["ABS_MT_POSITION_X"], "y": maks["ABS_MT_POSITION_Y"],
                "slot": min(9, maks["ABS_MT_SLOT"]), "punya": maks, "jari": "BTN_TOOL_FINGER" in b}))
    return max(calon, key=lambda c: c[0])[1] if calon else None


def ke_mentah(x, y, putar, maks_x, maks_y, lebar=2400, tinggi=1080):
    """Titik di layar mendatar -> koordinat layar sentuh, yang selalu dihitung dari HP tegak."""
    px, py = (tinggi - 1 - y, x) if putar == 1 else (y, lebar - 1 - x)
    return round(px * maks_x / (tinggi - 1)), round(py * maks_y / (lebar - 1))


class Sentuh:
    """Menyentuh layar langsung lewat alat sentuhnya.

    `input` harus menyalakan program Java dulu, jadi telatnya berubah-ubah puluhan milidetik. Yang ini
    cuma menulis beberapa byte. ketuk() hanya tengah layar, karena titik itu sama ke mana pun HP-nya diputar.
    """

    def __init__(self):
        self.p = self.info = None
        self.nomor = 4200
        self.putar, self._jari, self._kunci = 1, set(), threading.Lock()    # untuk jari yang ditahan
        self.format = "<qqHHi" if sys.maxsize > 2 ** 32 else "<iiHHi"

    def siap(self):
        if self.p and self.p.poll() is None:
            return True
        try:
            self.info = self.info or cari_sentuh(su("getevent -lp").decode(errors="replace"))
            if not self.info:
                return False
            self.p = subprocess.Popen(["su", "-c", f"cat > {self.info['alat']}"], stdin=subprocess.PIPE,
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=LINGKUNGAN, bufsize=0)
            time.sleep(0.4)
            return self.p.poll() is None
        except (HPError, OSError):
            return False

    def _kirim(self, kejadian):
        self.p.stdin.write(b"".join(struct.pack(self.format, 0, 0, *k) for k in kejadian + [(0, 0, 0)]))

    def jari(self, n, titik, turun=False):
        """Jari ke-n (0 atau 1) turun, bergeser, atau diangkat (titik None) di layar mendatar."""
        i = self.info
        kejadian = [(3, 0x2f, i["slot"] - n)]
        tombol = [0x14a] + [0x145] * i["jari"]
        with self._kunci:
            if titik is None:
                if n not in self._jari:
                    return True
                self._jari.discard(n)
                kejadian.append((3, 0x39, -1))
                kejadian += [(1, k, 0) for k in tombol] if not self._jari else []
            else:
                if turun:
                    self.nomor = 4200 + (self.nomor - 4199) % 1000
                    kejadian.append((3, 0x39, self.nomor))
                x, y = ke_mentah(*titik, self.putar, i["x"], i["y"])
                kejadian += [(3, 0x35, x), (3, 0x36, y)]
                if turun:
                    for nama, kode in (("ABS_MT_TOUCH_MAJOR", 0x30), ("ABS_MT_PRESSURE", 0x3a)):
                        if nama in i["punya"]:
                            kejadian.append((3, kode, max(1, min(60, i["punya"][nama] // 4))))
                    kejadian += [(1, k, 1) for k in tombol] if not self._jari else []
                    self._jari.add(n)
            try:
                self._kirim(kejadian)
                return True
            except (OSError, AttributeError):
                self.p = None
                self._jari.clear()
                return False

    def ketuk(self, ms):
        i = self.info
        self.nomor = 4200 + (self.nomor - 4199) % 1000
        turun = [(3, 0x2f, i["slot"]), (3, 0x39, self.nomor), (3, 0x35, i["x"] // 2), (3, 0x36, i["y"] // 2)]
        for nama, kode in (("ABS_MT_TOUCH_MAJOR", 0x30), ("ABS_MT_PRESSURE", 0x3a)):
            if nama in i["punya"]:
                turun.append((3, kode, max(1, min(60, i["punya"][nama] // 4))))
        jari = [0x14a] + [0x145] * i["jari"]
        try:
            self._kirim(turun + [(1, k, 1) for k in jari])
            time.sleep(ms / 1000)
            self._kirim([(3, 0x2f, i["slot"]), (3, 0x39, -1)] + [(1, k, 0) for k in jari])
            return True
        except OSError:
            self.p = None
            return False


class Aliran:
    """Gambar layar yang mengalir terus dari `screenrecord`, separuh ukuran, tanpa menyalakan program tiap gambar.

    `screencap` butuh sekitar 0,2 detik per gambar; di sini gambarnya sudah ada begitu diminta. Tidak semua HP bisa,
    jadi gambar pertamanya dicocokkan dulu dengan screencap, dan kalau tidak sama HP memakai cara biasa.
    """
    L, T = 1200, 540
    PERINTAH = f"exec screenrecord --output-format=raw-frames --size {L}x{T} -"
    UMUR = 0.04                             # kira-kira umur isi gambar waktu selesai diterima

    def __init__(self):
        self.p = self.gambar = None
        self.kabar = threading.Condition()
        self.terbalik = False

    def mulai(self):
        try:
            self.p = subprocess.Popen(["su", "-c", "PATH=/system/bin:/system/xbin:$PATH; " + self.PERINTAH],
                                      stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                      env=LINGKUNGAN, bufsize=0)
        except OSError:
            return False
        try:
            fcntl.fcntl(self.p.stdout.fileno(), 1031, 1 << 20)      # pipa 1 MB: lebih sedikit bolak-balik
        except OSError:
            pass
        self.gambar = None
        threading.Thread(target=self._baca, args=(self.p,), daemon=True).start()
        return True

    def _baca(self, p):
        """Selalu habiskan pipanya, supaya yang tersimpan selalu gambar terbaru."""
        n = self.L * self.T * 3
        try:
            while p is self.p:
                b = bytearray(n)
                v, i = memoryview(b), 0
                while i < n:
                    k = p.stdout.readinto(v[i:])
                    if not k:
                        return
                    i += k
                with self.kabar:
                    if p is not self.p:
                        return
                    self.gambar = time.time(), b
                    self.kabar.notify_all()
        except (OSError, ValueError):
            pass
        finally:
            with self.kabar:
                if p is self.p:
                    self.p = None
                self.kabar.notify_all()
            p.stdout.close()                # screenrecord berhenti sendiri begitu pipanya putus
            p.kill()
            p.wait()

    def ambil(self, sesudah, batas):
        """(waktu, gambar kecil) yang lebih baru dari `sesudah`, atau None."""
        with self.kabar:
            self.kabar.wait_for(lambda: self.p is None or self.gambar and self.gambar[0] > sesudah, batas)
            if not self.gambar or self.gambar[0] <= sesudah:
                return None
            t, b = self.gambar
        a = np.frombuffer(b, np.uint8).reshape(self.T, self.L, 3)
        return t, a[::-1] if self.terbalik else a

    def cocok(self, layar):
        """Bandingkan dengan screencap yang baru diambil: isinya sama? Sekalian lihat apakah gambarnya terbalik."""
        if layar.shape[:2] != (2 * self.T, 2 * self.L):
            return False
        g = self.ambil(0, 0.1)
        if g is None:
            return False
        acuan = layar[16:216:8, 16::16].astype(np.int16)            # bagian atas: panel judulnya tidak bergerak
        beda = [float(np.abs(a[8:108:4, 8::8].astype(np.int16) - acuan).mean()) for a in (g[1], g[1][::-1])]
        if min(beda) > 22:
            return False
        if beda[1] < beda[0]:
            self.terbalik = not self.terbalik
        return True

    def berhenti(self):
        self.p, p = None, self.p
        with self.kabar:
            self.kabar.notify_all()
        if p:
            p.terminate()


class HP:
    def __init__(self, cfg):
        self.cfg = cfg
        self._fokus = self._depan = None
        self._mata, self._jari = Cangkang(), Cangkang()
        self._ukuran = None
        self._mata2, self._antre, self._kembar = Cangkang(), [], True       # mata kedua, untuk layar_kembar
        self._lama, self._lama_kembar = 0.2, 0.0                            # lama satu tangkapan (detik)
        self._sentuh = Sentuh()
        self._alir, self._alir_siap, self._alir_gagal, self._alir_akhir = Aliran(), False, 0, 0.0
        self._cara = None                   # cara menahan jari: "langsung", "terbalik", atau "input"
        self.saat_gambar = 0.0              # kapan gambar terakhir mulai ditangkap
        self._bisa_tahan = None             # Android lama tidak punya `input motionevent`

    def _jepret(self, mata=None):
        if self._ukuran:
            try:
                return (mata or self._mata).jalankan("screencap", self._ukuran, 4)
            except HPError:
                self._ukuran = None         # shell bermasalah: pakai cara biasa dulu
                return su("screencap")
        d = su("screencap")
        self._ukuran = len(d) if len(d) > 10 ** 6 else None
        return d

    def _input(self, perintah, batas=10):
        try:
            self._jari.jalankan(perintah, None, batas)
        except HPError:
            # Jangan diulang: ketukannya mungkin sudah masuk. Pemanggil memeriksa layar.
            pass

    def layar(self):
        mulai = self.saat_gambar = time.time()
        a = self._urai(self._jepret())
        self._lama += 0.3 * (time.time() - mulai - self._lama)
        return a

    def layar_kembar(self):
        """Seperti layar(), tapi dua tangkapan berjalan selang-seling supaya jarak antargambarnya separuh.

        Panggil berturut-turut, lalu layar_selesai() begitu tidak perlu lagi.
        """
        if not self._kembar or not self._ukuran:
            return self.layar()
        if not self._antre:
            self._tangkap(self._mata)
            time.sleep(self._lama / 2)
            self._tangkap(self._mata2)
        t, mata, hasil = self._antre.pop(0)
        t.join(8)
        d, lama, self.saat_gambar = hasil if len(hasil) == 3 else (None, 0, self.saat_gambar)
        self._tangkap(mata)
        if d is None:
            self._buang_antre()
            self._kembar = False                # tidak didukung HP ini: kembali ke satu tangkapan
            return self.layar()
        self._lama_kembar += 0.2 * (lama - self._lama_kembar) if self._lama_kembar else lama
        if self._lama_kembar > 1.7 * self._lama:
            self._kembar = False                # malah saling memperlambat
            self._buang_antre()
        return self._urai(d)

    def layar_alir(self):
        """Gambar terbaru secepat mungkin, untuk menyetir. Panggil berturut-turut, lalu layar_selesai().

        Selama alirannya belum siap, atau kalau tidak jalan di HP ini, isinya sama dengan layar_kembar().
        """
        if not self._alir_siap:
            if self._alir_gagal < 2 and self._alir.p is None:
                self._alir_mulai = time.time()
                if not self._alir.mulai():
                    self._alir_gagal = 2
            a = self.layar_kembar()
            if self._alir_gagal < 2:
                if self._alir.ambil(0, 0) is not None and self._alir.cocok(a):
                    self._alir_siap, self._alir_akhir = True, 0.0
                elif self._alir.p is None or time.time() - self._alir_mulai > 3:
                    self._alir.berhenti()
                    self._alir_gagal += 1
            return a
        g = self._alir.ambil(self._alir_akhir, 0.4)
        if g is None:                       # layarnya diam, atau alirannya putus
            self._buang_antre()
            if self._alir.p is None:
                self._alir_siap = False
                self._alir_gagal += 1
            return self.layar()
        self._alir_akhir, a = g
        self.saat_gambar = g[0] - self._alir.UMUR
        penuh = np.empty((2 * Aliran.T, 2 * Aliran.L, 3), np.uint8)
        penuh[::2, ::2] = penuh[::2, 1::2] = penuh[1::2, ::2] = penuh[1::2, 1::2] = a
        return penuh

    @property
    def cara_lihat(self):
        return "aliran" if self._alir_siap else "screencap"

    def _tangkap(self, mata):
        hasil = []

        def kerja():
            mulai = time.time()
            try:
                d = mata.jalankan("screencap", self._ukuran, 4)
                hasil.extend((d, time.time() - mulai, mulai))
            except (HPError, TypeError):
                pass
        t = threading.Thread(target=kerja, daemon=True)
        t.start()
        self._antre.append((t, mata, hasil))

    def _buang_antre(self):
        """Buang tangkapan yang masih berjalan; gambarnya sudah basi."""
        while self._antre:
            self._antre.pop(0)[0].join(8)

    def layar_selesai(self):
        self._buang_antre()
        if self._alir.p:
            self._alir.berhenti()
        self._alir_siap = False

    @staticmethod
    def _urai(d):
        if len(d) < 16:
            raise HPError("screencap kosong (layar mati?)")
        l, t, fmt = struct.unpack("<III", d[:12])
        kepala = len(d) - l * t * 4
        if fmt not in (1, 2) or kepala not in (12, 16):
            raise HPError(f"format screencap tidak dikenal: {l}x{t} format {fmt}, {len(d)} byte")
        return np.frombuffer(d, np.uint8, offset=kepala).reshape(t, l, 4)[:, :, :3]

    def ketuk(self, x, y):
        self.ketuk_banyak([(x, y)], 0)

    def siap_kilat(self):
        """True kalau tengah layar bisa diketuk tanpa lewat program `input`."""
        return self._sentuh.siap()

    def ketuk_kilat(self):
        return self._sentuh.ketuk(int(self.cfg["tahan_ms"]))

    def ketuk_banyak(self, titik, jeda):
        # Ditahan sebentar: `input tap` selesai dalam 1 frame dan sering tidak ditangkap game.
        ms = int(self.cfg["tahan_ms"])
        self._input(f"; sleep {jeda:.2f}; ".join(
            f"input swipe {int(x)} {int(y)} {int(x)} {int(y)} {ms}" for x, y in titik), 15)

    def seret(self, x, y, x2, y2, ms=350):
        self.seret_banyak([(x, y, x2, y2, ms)])

    def seret_banyak(self, garis):
        """Banyak seretan berurutan dalam satu perintah: [(x, y, x2, y2, ms), ...]."""
        self._input("; ".join("input swipe " + " ".join(str(int(v)) for v in (*dalam(*g[:2]), *dalam(*g[2:4]), g[4]))
                              for g in garis), 20)

    def seret_latar(self, garis):
        """seret_banyak di belakang, supaya layar bisa dibaca selagi mengusap. Selesaikan dengan tunggu()."""
        t = threading.Thread(target=self.seret_banyak, args=(garis,), daemon=True)
        t.start()
        return t

    def tahan(self, x, y, ms):
        self._input(f"input swipe {int(x)} {int(y)} {int(x)} {int(y)} {int(ms)}")

    def tahan_latar(self, x, y, ms):
        """Tahan layar di belakang, supaya layar bisa dibaca selagi ditahan."""
        t = threading.Thread(target=self.tahan, args=(x, y, ms), daemon=True)
        t.start()
        return t

    # ---------- seretan berbelok ----------
    def _punya_tahan(self):
        if self._bisa_tahan is None:
            try:
                self._bisa_tahan = b"motionevent" in su("input 2>&1 || true")
            except HPError:
                self._bisa_tahan = False
        return self._bisa_tahan

    def telusuri(self, titik):
        """Satu usapan yang berbelok mengikuti `titik`."""
        titik = [dalam(*t) for t in titik]
        if self._punya_tahan():
            jenis = ["DOWN"] + ["MOVE"] * (len(titik) - 1)
            self._input("; ".join(f"input motionevent {j} {x} {y}" for j, (x, y) in zip(jenis, titik)) +
                        f"; input motionevent UP {titik[-1][0]} {titik[-1][1]}", 15)
        else:
            self._input("; ".join(f"input swipe {a[0]} {a[1]} {b[0]} {b[1]} 60" for a, b in zip(titik, titik[1:])), 15)

    # Jari yang ditahan sambil layarnya dibaca, supaya bisa digeser dan dilepas tepat waktu.
    def mulai_tahan(self, x, y):
        """False kalau Android-nya tidak mendukung."""
        if not self._punya_tahan():
            return False
        self._input(f"input motionevent DOWN {int(x)} {int(y)}")
        return True

    def geser_tahan(self, x, y):
        self._input(f"input motionevent MOVE {int(x)} {int(y)}")

    def lepas(self, x, y):
        self._input(f"input motionevent UP {int(x)} {int(y)}")

    # Jari untuk menyetir: 0 = joystick, 1 = rem. Dua-duanya bisa ditahan bersamaan, kecuali lewat `input`.
    def siap_jari(self):
        """Pilih cara menyentuh yang paling cepat. Dipanggil sebelum mulai menyetir."""
        if self._cara is None:
            self._cara = "langsung"
        if self._cara != "input" and not (self._sentuh.siap() and self._sentuh.info["slot"] > 0):
            self._cara = "input"
        if self._cara != "input":
            self._sentuh.putar = self._putaran() if self._cara == "langsung" else 4 - self._putaran()
        return self._cara

    @staticmethod
    def _putaran():
        """1 atau 3: sisi mana yang di atas selagi HP mendatar."""
        try:
            s = su("dumpsys window displays | grep -oE 'mCurrentRotation=[A-Z_0-9]+'; "
                   "dumpsys input | grep -oE 'SurfaceOrientation: [0-9]'").decode(errors="replace")
        except HPError:
            return 1
        c = re.search(r"mCurrentRotation=(?:ROTATION_)?(\d+)", s)
        if c and c[1] in ("90", "270", "1", "3"):
            return 1 if c[1] in ("90", "1") else 3
        return 3 if "SurfaceOrientation: 3" in s else 1

    def ganti_jari(self):
        """Motornya tidak menurut: coba cara menyentuh berikutnya."""
        for n in (0, 1):
            self.jari_naik(n)
        self._cara = {"langsung": "terbalik"}.get(self._cara, "input")
        return self.siap_jari()

    def jari_turun(self, n, x, y, x2=None, y2=None):
        """Jari turun di (x, y), lalu langsung digeser ke (x2, y2) kalau ada."""
        if self._cara == "input":
            if x2 is None:
                self._input(f"input motionevent DOWN {int(x)} {int(y)}")
            else:
                self._input(f"input motionevent DOWN {int(x)} {int(y)}; input motionevent MOVE {int(x2)} {int(y2)}")
            return
        self._sentuh.jari(n, (x, y), True)
        if x2 is not None:
            time.sleep(0.012)
            self._sentuh.jari(n, (x2, y2))

    def jari_geser(self, n, x, y):
        if self._cara == "input":
            self._input(f"input motionevent MOVE {int(x)} {int(y)}")
        else:
            self._sentuh.jari(n, (x, y))

    def jari_naik(self, n, x=1200, y=540):
        if self._cara == "input":
            self._input(f"input motionevent UP {int(x)} {int(y)}")
        else:
            self._sentuh.jari(n, None)

    def tunggu(self, t):
        t.join(10)

    def _cek_fokus(self):
        try:
            s = su("dumpsys window | grep -E 'mCurrentFocus|mFocusedApp'").decode(errors="replace")
            self._depan = urai_fokus(s)
            return self.cfg["paket"] in s if "/" in s else None
        except HPError:
            self._depan = None
            return None

    def game_di_depan(self):
        """True/False, atau None kalau Android tidak memberi tahu. Diperbarui di belakang layar."""
        if self._fokus is None:
            self._fokus = [self._cek_fokus()]

            def pantau():
                while True:
                    time.sleep(1.5)
                    self._fokus[0] = self._cek_fokus()
            threading.Thread(target=pantau, daemon=True).start()
        return self._fokus[0]

    def depan(self, segar=False):
        """(paket, activity) yang tampil di depan, atau None kalau tidak tahu."""
        if segar and self._fokus is not None:
            self._fokus[0] = self._cek_fokus()
        else:
            self.game_di_depan()
        return self._depan

    def kembali(self):
        self._input("input keyevent 4")

    def notifikasi(self, teks):
        aman = re.sub(r"[^\w .,:/!?()%-]", "", teks)
        def kirim():
            try:
                subprocess.run(["su", "2000", "-c",
                                f"/system/bin/cmd notification post -t WarungBot warungbot '{aman}'"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               env=LINGKUNGAN, timeout=8)
            except (OSError, subprocess.SubprocessError):
                pass
        threading.Thread(target=kirim, daemon=True).start()

    def buang_foto(self, pola):
        """Hapus foto layar buatan bot versi lama. Berkas lain di folder itu tidak disentuh."""
        su(f"cd /sdcard/WarungBot 2>/dev/null || exit 0; ls | grep -Ex '{pola}' | xargs rm -f; "
           "cd / && rmdir /sdcard/WarungBot 2>/dev/null; true")

    def dengar_volume(self, saat_dobel):
        """Tombol volume ditekan 2x cepat -> saat_dobel(). Jalan di belakang layar."""
        nama, kode_tombol = (("KEY_VOLUMEDOWN", 114) if self.cfg["tombol_jeda"] == "bawah"
                             else ("KEY_VOLUMEUP", 115))
        try:
            daftar = su("getevent -lp").decode(errors="replace")
        except HPError:
            return False
        alat = [re.search(r"(/dev/input/event\d+)", b)[1]
                for b in re.split(r"(?=add device)", daftar)
                if nama in b and "/dev/input/event" in b]
        ukuran = 24 if sys.maxsize > 2 ** 32 else 16
        akhir = [0.0]

        def baca(path):
            try:
                p = subprocess.Popen(["su", "-c", f"cat {path}"], stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, env=LINGKUNGAN)
            except OSError:
                return
            while True:
                d = p.stdout.read(ukuran)
                if len(d) < ukuran:
                    return
                jenis, kode, nilai = struct.unpack("<HHi", d[-8:])
                if jenis == 1 and kode == kode_tombol and nilai == 1:
                    kini = time.time()
                    if kini - akhir[0] < 0.7:
                        akhir[0] = 0.0
                        saat_dobel()
                    else:
                        akhir[0] = kini
        for path in alat:
            threading.Thread(target=baca, args=(path,), daemon=True).start()
        return bool(alat)
