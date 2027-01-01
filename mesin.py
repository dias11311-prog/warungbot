"""Otak bot: baca pesanan, ketuk barang, pastikan angkanya naik, baru lanjut."""
import base64
import json
import os
import re
import time
import traceback

import numpy as np

from angkut import Angkut
from baca import LEBAR, TINGGI
from belanja import Belanja, Harga, StokKurang
from harian import Harian
from hp import HPError
from iklan import Iklan, Promosi
from layar import Bawaan
from mancing import Mancing
from minigame import Adu, Bungkus, Kembalian, Popup, Qris
from laundry import Laundry
from padi import Padi
from lawan import Preman, Tebak
from ojek import Ojek, OjekHP
from sampingan import (Antar, Cuci, Energi, Gosok, Jalan, Kebun, Lomba, Noda, Obrolan, Packing, Pel, Pilih, Rengginang,
                       Selipan)
from tagih import Tagih
from tampilan import Jari, Tampilan

SEPI = 1.5             # detik tanpa pembeli sebelum bot boleh membuka HP atau popup
UKURAN_TOMBOL = 36     # setengah sisi potongan gambar tombol yang diajarkan
FOTO_LAMA = r"[0-9]{4}-[0-9]{6}-[a-z-]+\.png"    # misalnya 0204-173905-layar-asing.png


TERTUTUP = {(1620, 709), (1801, 709), (1981, 709)}      # slot rak di belakang kotak "Stok masuk"


class Mesin:
    def __init__(self, hp, pembaca, cfg, folder, jam=time):
        self.hp, self.pembaca, self.cfg, self.folder, self.jam = Jari(hp), pembaca, cfg, folder, jam
        self.jalan = True
        self.status = "mulai"
        self.log = []
        self.terakhir = None                # frame game terakhir, untuk panel "ajari tombol"
        self.selesai = self.gagal = 0
        self._asing_sejak = None
        self._riwayat_tombol = {}
        self._mati = set()
        self._pesan_error = None
        os.makedirs(folder, exist_ok=True)
        self.tombol = self._muat_tombol()
        self.bawaan = Bawaan(pembaca)
        self.tampilan = Tampilan(self.bawaan)
        self._asli = None                   # gambar layar sebelum dikembalikan ke letak lama
        self.konteks = None                 # layar terakhir yang dikenal: "warung", "luar", "mancing", "kerja"
        self.belanja = Belanja(self)
        self.harga = Harga(self)
        self.harian = Harian(self)
        self.tagih = Tagih(self)
        self.ojek = Ojek(self)
        self.modul = [Popup(self), Kembalian(self), Bungkus(self), Adu(self), Mancing(self),
                      Pilih(self), Pel(self), Gosok(self), Kebun(self), Cuci(self), Noda(self), Packing(self), Antar(self), Angkut(self), Rengginang(self),
                      StokKurang(self), Padi(self), Preman(self), Tebak(self), Laundry(self), Selipan(self), Obrolan(self), Qris(self), self.ojek, OjekHP(self), Jalan(self)]
        self.energi = Energi(self)
        self.iklan = Iklan(self)
        self.promosi = Promosi(self)
        self._modul_akhir = None
        self._galat = 0                     # galat beruntun sejak nyala; None sesudah sekali berhasil
        self._cek_stok = 0.0
        self._kabur = None                  # sejak kapan pesanan yang sama tidak terbaca jelas
        self._diam = [None, 0.0, False]     # [keadaan, sejak, sudah dicatat]: untuk mencatat kenapa bot diam
        self._cek_luar = 0.0
        self._sepi = None                   # sejak kapan tidak ada pembeli
        self.saat_ramai = True              # belanja dan harga juga boleh diurus selagi ada pembeli
        self._cek_ramai, self._rugi, self._coba_habis, self._ramai_lagi = 0.0, 0, 0.0, 0.0
        self._slot_kosong = set()           # slot yang isinya bukan barang
        self.jeda = self._jeda_atur = cfg["jeda_ketuk"]     # melambat sendiri kalau ada ketukan yang hilang
        try:
            with open(os.path.join(folder, "rak.json")) as f:
                self.peta = {n: tuple(t) for n, t in json.load(f).items()}
        except (OSError, ValueError, AttributeError, TypeError):
            self.peta = {}

    # ---------- catatan ----------
    def catat(self, teks, penting=False):
        self.log.append(time.strftime("%H:%M:%S ") + teks)
        del self.log[:-200]
        print(self.log[-1], flush=True)
        if penting:
            self.hp.notifikasi(teks)

    def _catat_diam(self, a, keadaan, rinci="", detik=8):
        """Bot tidak mengerjakan apa-apa di keadaan yang sama terus: tulis sebabnya, sekali saja."""
        kini = self.jam.time()
        if keadaan != self._diam[0]:
            self._diam = [keadaan, kini, False]
        elif not self._diam[2] and kini - self._diam[1] > detik:
            self._diam[2] = True
            j = self.harian.jam(a)
            self.catat(f"bot diam: {keadaan}" + (f" ({rinci})" if rinci else "") +
                       (", jam game %02d.%02d" % divmod(j, 60) if j is not None else "") + f", terakhir di {self.konteks}")

    def ganti_jalan(self):
        self.jalan = not self.jalan
        self.catat("LANJUT" if self.jalan else "JEDA", penting=True)

    def _buang_tangkapan(self):
        """Versi lama menyimpan foto layar tak dikenal: hapus yang tersisa, hanya yang bernama buatan bot."""
        lama = os.path.join(self.folder, "tangkapan")
        try:
            for n in os.listdir(lama) if os.path.isdir(lama) else []:
                if re.fullmatch(FOTO_LAMA, n):
                    os.remove(os.path.join(lama, n))
            self.hp.buang_foto(FOTO_LAMA)
            os.rmdir(lama)
        except (OSError, HPError):
            pass

    # ---------- tombol yang diajarkan ----------
    def _berkas_tombol(self):
        return os.path.join(self.folder, "tombol.json")

    def _muat_tombol(self):
        try:
            with open(self._berkas_tombol()) as f:
                return json.load(f)
        except (OSError, ValueError):
            return []

    def _simpan_tombol(self):
        sementara = self._berkas_tombol() + ".baru"
        with open(sementara, "w") as f:
            json.dump(self.tombol, f)
        os.replace(sementara, self._berkas_tombol())

    def ajari(self, layar, nama, x, y):
        s = UKURAN_TOMBOL
        x, y = min(max(x, s + 8), LEBAR - s - 8), min(max(y, s + 8), TINGGI - s - 8)
        a = np.ascontiguousarray(layar[y - s:y + s, x - s:x + s])
        self.tombol = [t for t in self.tombol if t["nama"] != nama] + [
            {"nama": nama, "x": x, "y": y, "gambar": base64.b64encode(a.tobytes()).decode()}]
        self._mati.discard(nama)
        self._simpan_tombol()
        self.catat("tombol diajarkan: " + nama)

    def lupakan(self, nama):
        self.tombol = [t for t in self.tombol if t["nama"] != nama]
        self._simpan_tombol()

    def _tombol_terlihat(self, layar):
        s = UKURAN_TOMBOL
        for t in self.tombol:
            if t["nama"] in self._mati:
                continue
            a = np.frombuffer(base64.b64decode(t["gambar"]), np.uint8).reshape(2 * s, 2 * s, 3)[::2, ::2]
            for dy in (0, -4, 4):
                for dx in (0, -4, 4):
                    x, y = t["x"] + dx, t["y"] + dy
                    b = layar[y - s:y + s, x - s:x + s][::2, ::2]
                    if np.abs(a.astype(np.int16) - b).mean() < 14:
                        return t
        return None

    def _tekan_tombol(self, t):
        kini = self.jam.time()
        r = [w for w in self._riwayat_tombol.get(t["nama"], []) if kini - w < 25] + [kini]
        self._riwayat_tombol[t["nama"]] = r
        if len(r) > 6:
            self._mati.add(t["nama"])
            self.catat(f"tombol {t['nama']} ditekan terus tapi tidak hilang, dimatikan dulu", True)
            return
        self.catat("tekan tombol: " + t["nama"])
        self.hp.ketuk(t["x"], t["y"])
        self.jam.sleep(1.0)

    # ---------- layar ----------
    def _frame(self, petak=None, kembar=False, alir=False):
        """petak: bagian layar (letak lama) yang dibutuhkan, supaya minigame yang buru-buru lebih cepat."""
        a = self.hp.layar_alir() if alir else self.hp.layar_kembar() if kembar else self.hp.layar()
        self.hp.baru = None
        if a.shape[:2] == (LEBAR, TINGGI):
            return None                     # layar tegak: game tidak di depan
        if a.shape[:2] != (TINGGI, LEBAR):
            raise HPError(f"resolusi {a.shape[1]}x{a.shape[0]}, bot ini dibuat untuk {LEBAR}x{TINGGI}")
        nama = self.tampilan.nama(a)
        self.hp.baru = self._asli = None
        if nama:
            asli, a = a, self.tampilan.ke_lama(a, nama, petak)
            self.hp.baru, self._asli = nama, (a, asli)
        return a

    def _baca(self):
        a = self._frame()
        if a is None:
            return None, None
        p = self.pembaca.pesanan(a)
        if p is not None:
            self.terakhir = a
        return a, p

    @staticmethod
    def _tanda(pesanan):
        return [(b["nama"], b["jumlah"][1] if b["jumlah"] else None) for b in pesanan]

    # ---------- posisi rak ----------
    def _ingat(self, nama, titik):
        self.peta = {n: t for n, t in self.peta.items() if t != titik}
        self.peta[nama] = titik
        with open(os.path.join(self.folder, "rak.json"), "w") as f:
            json.dump(self.peta, f)

    def _slot(self, baris, layar):
        nama = baris["nama"]
        if nama in self.peta:
            if self.pembaca.masih_cocok(nama, layar, self.peta[nama]):
                return self.peta[nama]      # kalau tidak cocok, labelnya bisa cuma tertutup sekejap
            if self._kotak_stok(layar) and self.peta[nama] in TERTUTUP:
                return self.peta[nama]      # kotak "Stok masuk" dari kurir menutupi labelnya, barangnya tetap di situ
        r = self.pembaca.cari_di_rak(baris, self.pembaca.rak(layar))
        if r is None:
            return None
        if nama:
            self._ingat(nama, (r["x"], r["y"]))
        return r["x"], r["y"]

    @staticmethod
    def _kotak_stok(a):
        """Kotak "Stok masuk" di bawah rak kanan: garis kuning di tepi kirinya, sesudah kurir datang."""
        r = a[770:870, 1616:1636].astype(np.int16)
        return bool(((r[..., 0] > 200) & (r[..., 1] > 140) & (r[..., 2] < 110)).any(1).mean() > 0.9)

    def _hafalkan_rak(self, layar):
        """Selagi menganggur, kenali satu slot yang belum dihafal. True kalau ada yang dikerjakan."""
        if self._kotak_stok(layar):
            return False                    # labelnya tertutup sebentar, jangan dicap kosong
        kenal = set(self.peta.values()) | self._slot_kosong
        for r in self.pembaca.rak(layar):
            t = (r["x"], r["y"])
            if t not in kenal:
                nama = self.pembaca.kenali_slot(r)
                if nama:
                    self._ingat(nama, t)
                else:
                    self._slot_kosong.add(t)
                return True
        return False

    # ---------- melayani ----------
    def _ketuk_barang(self, titik):
        """Ketuk sederet barang. False kalau pesanannya keburu ganti di tengah jalan."""
        if self.cfg["mode"] == "seret":
            for t in titik:
                self.hp.seret(*t, *self.cfg["titik_kresek"])
        else:
            self.hp.ketuk_banyak(titik, self.jeda)

    def _tunggu_stok(self, a, p):
        """Sisa pesanannya tertulis HABIS: begitu kurir datang dan raknya terisi, langsung diambilkan."""
        self.status = "barangnya habis, menunggu kurir"
        kini = self.jam.time()
        if kini - self._coba_habis >= 1.5:
            titik = [t for t in (self._slot(b, a) for b in p if b.get("habis")) if t]
            titik = [t for t in titik if self.belanja.sisa(a, *t) != 0]
            if titik:
                self._coba_habis = kini
                self.catat("stoknya sudah datang, pesanan yang tadi habis dilengkapi")
                self._ketuk_barang(titik)
                self.jam.sleep(0.4)
                return
        self.jam.sleep(0.15)

    def layani(self, layar, pesanan):
        mulai, sebagian = self.jam.time(), False
        if self._jeda_atur != self.cfg["jeda_ketuk"]:       # baru diubah dari panel
            self.jeda = self._jeda_atur = self.cfg["jeda_ketuk"]
        # Kalau ada yang belum jelas (kertas masih bergerak), baca ulang sampai dua kali sama.
        for _ in range(8):
            if all(b["lengkap"] or b.get("habis") or (b["nama"] and b["jumlah"]) for b in pesanan):
                sebagian = any(b.get("habis") for b in pesanan)
                break
            lama = [(b["nama"], b["jumlah"]) for b in pesanan]
            self.jam.sleep(0.08)
            layar, pesanan = self._baca()
            if not pesanan:
                return
            kini = [(b["nama"], b["jumlah"]) for b in pesanan]
            if kini == lama and all(b["jumlah"] or b["lengkap"] for b in pesanan):
                break
            # Kertasnya diam tapi satu-dua angka tertutup tulisan "+Rp5.000": kerjakan yang jelas dulu.
            jelas = [b for b in pesanan if b["nama"] and b["jumlah"] and b["jumlah"][0] < b["jumlah"][1]]
            if kini == lama and jelas:
                sebagian = True
                break
        else:
            # Sama terus dan tidak juga jelas: kerjakan yang namanya kelihatan, satu ketukan lalu baca lagi.
            self.status = "pesanan belum terbaca jelas"
            kini, sama = self.jam.time(), self._tanda(pesanan)
            if self._kabur is None or self._kabur[0] != sama:
                self._kabur = [sama, mulai, 0]
            self._catat_diam(layar, self.status, ", ".join(f"{b['nama'] or '?'} {b['jumlah'] or '?'}" for b in pesanan), 4)
            ragu = [b for b in pesanan if not b["lengkap"] and b["jumlah"] is None and (b["nama"] or b["gambar"] is not None)]
            if kini - self._kabur[1] < 2.5 or not ragu or self._kabur[2] >= 5:
                return
            self._kabur[1:] = [kini, self._kabur[2] + 1]
            titik = [t for t in (self._slot(b, layar) for b in ragu) if t]
            if titik:
                self.catat("jumlahnya tidak terbaca, dicoba satu dulu: " + ", ".join(b["nama"] or "?" for b in ragu))
                self._ketuk_barang(titik)
                self.jam.sleep(0.5)
            return

        tanda = self._tanda(pesanan)
        for b in pesanan:
            if sebagian and not (b["lengkap"] or (b["nama"] and b["jumlah"])):
                b["jumlah"] = (0, 0)                # belum terbaca: dikerjakan di putaran berikutnya
            b["jumlah"] = b["jumlah"] or (1, 1)     # hijau tapi angkanya kabur: sudah lengkap
        ada = [b["jumlah"][0] for b in pesanan]
        minta = [b["jumlah"][1] for b in pesanan]
        nama = [b["nama"] or "barang tak dikenal" for b in pesanan]
        self.catat("pesanan: " + ", ".join(f"{n} {a}/{m}" for n, a, m in zip(nama, ada, minta)))
        self.status = "melayani"
        slot = [self._slot(b, layar) if a < m else None for b, a, m in zip(pesanan, ada, minta)]
        dicari = [0] * len(ada)
        gagal, tunda, sudah_lapor = [0] * len(ada), [0.0] * len(ada), set()
        pertama = None

        def macet(i, pesan):
            tunda[i] = self.jam.time() + self.cfg["jeda_coba_lagi_macet"]
            if i not in sudah_lapor:
                sudah_lapor.add(i)
                self.catat(pesan, True)

        while self.jalan and any(a < m for a, m in zip(ada, minta)):
            kini = self.jam.time()
            siap = [i for i in range(len(ada)) if ada[i] < minta[i] and tunda[i] <= kini]
            for i in [i for i in siap if slot[i] is None]:
                a, p = self._baca()
                if not p or self._tanda(p) != tanda:
                    break
                slot[i] = self._slot(p[i], a)
                if slot[i] is None:
                    # Labelnya bisa tertutup sekejap oleh barang yang melayang: jangan langsung menunggu lama.
                    dicari[i] += 1
                    if dicari[i] % 4:
                        tunda[i] = self.jam.time() + 0.25
                    else:
                        macet(i, f"{nama[i]} tidak ketemu di rak")
            siap = [i for i in siap if slot[i] is not None]
            if not siap:
                self.jam.sleep(0.1)
                # Sisanya macet, biasanya karena stoknya kosong: jangan cuma ditunggu, belanja sekarang.
                a, p = self._baca()
                if p and self._urus_ramai(a, p):
                    return
                hasil = self._cek(tanda, ada)
                if hasil is None:
                    break
                ada = hasil
                continue

            # Barang berbeda diketuk bergantian, lebih jarang hilang daripada satu barang beruntun.
            kurang = {i: minta[i] - ada[i] for i in siap}
            antre = []
            while any(kurang.values()):
                for i in siap:
                    if kurang[i]:
                        kurang[i] -= 1
                        # Ketukan sebelumnya tidak masuk: geser sedikit, masih di gambar barang yang sama.
                        dx, dy = ((0, 0), (-22, 18), (20, -14))[gagal[i] % 3]
                        antre.append((slot[i][0] + dx, slot[i][1] + dy))
            pertama = pertama or self.jam.time()
            sebelum = list(ada)
            isi = max(1, min(6, int(1.5 / (self.jeda + 0.1))))      # makin pelan makin sering dicek
            for n in range(0, len(antre), isi):
                if n:
                    # Pesanan panjang: pastikan pembelinya masih sama sebelum lanjut.
                    usai = self.jam.time()
                    if not self.jalan or self._cek(tanda, ada) is None:
                        break
                    self.jam.sleep(max(0.0, usai + self.jeda - self.jam.time()))
                self._ketuk_barang(antre[n:n + isi])

            # Tunggu angkanya berhenti naik. Baru sesudah itu sisanya dianggap ketukan hilang,
            # supaya tidak kelebihan barang.
            batas = self.jam.time() + self.cfg["tunggu_konfirmasi"]
            while True:
                hasil = self._cek(tanda, ada)
                if hasil is None or all(hasil[i] >= minta[i] for i in siap):
                    break
                if hasil != ada:
                    ada, batas = hasil, self.jam.time() + self.cfg["tunggu_konfirmasi"]
                elif self.jam.time() >= batas:
                    break
                self.jam.sleep(0.03)
            if hasil is None:
                ada = list(minta) if len(siap) == sum(s < m for s, m in zip(sebelum, minta)) else ada
                break
            ada = hasil
            hilang = [i for i in siap if ada[i] < minta[i]]
            for i in hilang:
                gagal[i] = 0 if ada[i] > sebelum[i] else gagal[i] + 1
                if gagal[i] >= self.cfg["maks_ulang"]:
                    gagal[i] = 0
                    macet(i, f"{nama[i]} tidak mau masuk, kemungkinan stok habis")
                    self.peta.pop(nama[i], None)        # atau raknya sudah berubah: cari ulang letaknya
                    slot[i] = None
            if any(ada[i] > sebelum[i] for i in siap):
                # Ada yang masuk dan ada yang hilang = terlalu cepat untuk HP ini.
                if hilang:
                    self.jeda = max(self.cfg["jeda_ketuk"], min(self.jeda * 1.3, 0.45))
                    self.catat(f"ada ketukan hilang, jeda jadi {self.jeda:.2f} dtk")
                else:
                    self.jeda = max(self.jeda * 0.9, self.cfg["jeda_ketuk"])

        if not self.jalan:
            return
        if sebagian:
            return
        if all(a >= m for a, m in zip(ada, minta)):
            self.selesai += 1
            self.catat(f"pesanan lengkap dalam {self.jam.time() - mulai:.1f} dtk "
                       f"(mulai ketuk {(pertama or mulai) - mulai:.1f} dtk, total {self.selesai})")
            self._setelah_lengkap(tanda)
        else:
            self.gagal += 1
            self.catat(f"pembeli pergi / pesanan berubah sebelum lengkap (total {self.gagal})")

    def _cek(self, tanda, ada):
        """Jumlah terbaru tiap baris; None kalau pesanannya sudah berganti/hilang."""
        for _ in range(3):
            _, p = self._baca()
            if p and len(p) == len(tanda):
                cocok = True
                baru = list(ada)
                for i, (b, (nama, minta)) in enumerate(zip(p, tanda)):
                    if b["jumlah"] is None:
                        if b["lengkap"]:
                            baru[i] = max(baru[i], minta or 1)
                        continue            # kalau tidak hijau: sedang beranimasi
                    if (minta and b["jumlah"][1] != minta) or (b["nama"] and nama and b["nama"] != nama):
                        cocok = False
                    baru[i] = b["jumlah"][0]
                if cocok:
                    return baru
            self.jam.sleep(0.05)
        return None

    def _setelah_lengkap(self, tanda):
        """Tunggu kertas berganti. Kalau diam, rekam layarnya: itu langkah yang belum dikenal bot."""
        self.status = "menunggu pembayaran"
        mulai = self.jam.time()
        while self.jalan and self.jam.time() - mulai < 6:
            self.jam.sleep(0.15)
            a, p = self._baca()
            if a is None:
                return
            if p is None or self._tanda(p) != tanda:
                return                      # sudah dibayar, atau muncul popup
            if any(not b["lengkap"] and b["jumlah"] and b["jumlah"][0] < b["jumlah"][1] for b in p):
                return                      # pembeli berikutnya memesan barang yang sama persis
            t = self._tombol_terlihat(a)
            if t and self.hp.game_di_depan():
                self._tekan_tombol(t)
                return
        self.catat("pesanan sudah lengkap tapi game menunggu sesuatu, cek HP", True)

    def _catat_konteks(self, modul):
        if modul.nama == "jalan":
            self.konteks = {"luar": "luar", "warung": "warung"}.get(modul.apa, self.konteks)
        elif modul.nama == "mancing" or modul.nama == "belum diukur":
            self.konteks = "mancing"
        elif modul.nama not in ("popup", "selipan", "obrolan"):
            self.konteks = "kerja"

    def _dimatikan(self, modul, a):
        """True kalau minigame ini dimatikan di panel: layarnya dikenal, tapi pemain yang main."""
        n = modul.nama
        if n == "nasi kotak" and self.bawaan.ada_judul(a, "sembako"):
            n = "sembako"
        if n == "adu":
            return modul.latihan(a) or not self.cfg["adu_peringkat"]
        if n == "lawan preman":
            return not self.cfg["lawan_preman"]
        return n in self.cfg["game_mati"] or (isinstance(modul, Lomba) and n not in ("tebak", "ojek") and not self.cfg["sampingan"])

    def _warung_di_luar(self, a):
        """True kalau kertas pesanan kelihatan walaupun layarnya mirip di luar warung. Dicek sesekali."""
        kini = self.jam.time()
        if kini - self._cek_luar < 1.5:
            return False
        ada = bool(self.pembaca.pesanan(a))
        self._cek_luar = 0.0 if ada else kini
        return ada

    def _urus_ramai(self, a, p):
        """Stok dan harga diurus walaupun ada pembeli: jam game berhenti selama HP terbuka, jadi pembelinya menunggu.

        Menunggu sepi saja tidak cukup: kalau warungnya ramai terus, stoknya keburu habis.
        """
        kini = self.jam.time()
        if not self.saat_ramai and kini > self._ramai_lagi:
            self.saat_ramai, self._rugi = True, 2       # sekali lagi; gagal berarti menunggu sepi lagi
        if not p or not self.saat_ramai or kini - self._cek_ramai < 3:
            return False
        self._cek_ramai = kini
        if self.belanja.perlu(a):
            alat, kerja = self.belanja, self.belanja.kerja
        elif self.harga.perlu(a):
            alat, kerja = self.harga, lambda: self.harga.kerja(self.harga.salah(a))
        else:
            return False
        kerja()
        # Kalau ternyata HP tidak bisa dibuka atau pembelinya malah pergi, kembali ke cara lama.
        b = self.belanja._tunggu(lambda b: self.pembaca.pesanan(b) is not None, 2)
        q = self.pembaca.pesanan(b) if b is not None else None
        if not alat.terbuka or q is not None and self._tanda(q) != self._tanda(p):
            self._rugi += 1
            if self._rugi >= 3:
                self.saat_ramai, self._ramai_lagi = False, self.jam.time() + 300
                self.catat("belanja selagi ada pembeli tidak berhasil, sekarang menunggu sepi dulu")
        elif q is not None:
            self._rugi = 0
        return True

    def _kerjakan(self, modul, a):
        if self._dimatikan(modul, a):
            self.status = "dimatikan di panel, kamu yang main"
            self.jam.sleep(0.4)
        else:
            modul.kerja(a)

    def langkah(self):
        """Satu putaran. Dipanggil terus oleh program utama."""
        if not self.jalan:
            self.status = "JEDA"
            self.hp.baru = None
            self.jam.sleep(0.4)
            return
        self.hp.baru = None                 # iklan dan tombol belajar memakai letak layar apa adanya
        if self.iklan.langkah():
            self._asing_sejak = self._modul_akhir = None
            return
        if self.hp.game_di_depan() is False:
            self.status = "game tidak di depan, bot diam"
            self._asing_sejak = None
            self.jam.sleep(1.5)
            return
        a = self._frame()
        if a is None:
            self.status = "layar tegak, bot diam"
            self.jam.sleep(1.5)
            return
        if self.iklan.lihat(a):
            return
        # Lagi jalan: warga cuma sebentar di dekat kita, jadi jangan periksa layar lain dulu.
        jalan = self.modul[-1]
        if self._modul_akhir is None and jalan.lapang(a) and jalan.kenal(a) and not self._warung_di_luar(a):
            self._asing_sejak, self.terakhir, self.konteks = None, a, "luar"
            jalan.kerja(a)
            return
        # Minigame butuh cepat: cek dulu apakah masih di layar yang sama seperti tadi.
        if self._modul_akhir and self._modul_akhir.kenal(a):
            self.terakhir = a
            self._kerjakan(self._modul_akhir, a)
            return
        self._modul_akhir = None
        p = self.pembaca.pesanan(a)
        if p is not None and not any(b["nama"] for b in p) and len(self.pembaca.rak(a)) < 3:
            p = None                        # halaman masjid sore hari sewarna kertas, tapi tidak ada raknya
        if p is None:
            for modul in self.modul:
                if modul.kenal(a):
                    self._asing_sejak = None
                    # Popup dan dialog muncul di atas layar jalan, jadi modul itu tidak boleh menempel.
                    self._modul_akhir = None if modul.nama == "jalan" else modul
                    self.terakhir = a
                    self.iklan.kenal_game()
                    self._catat_konteks(modul)
                    self._kerjakan(modul, a)
                    return
        else:
            self.terakhir, self.konteks = a, "warung"
            self.iklan.kenal_game()
        if p != []:
            self._sepi = None
        if self._urus_ramai(a, p):
            return
        belum = p and any(not b["lengkap"] and (b["jumlah"] is None or b["jumlah"][0] < b["jumlah"][1]) for b in p)
        if belum:
            self._asing_sejak = None
            if not self.cfg["melayani"]:
                self.status = "melayani dimatikan di panel, kamu yang layani"
                self.jam.sleep(0.4)
                return
            if any(b.get("habis") for b in p) and all(b.get("habis") or b["lengkap"] or b["jumlah"] and
                                                      b["jumlah"][0] >= b["jumlah"][1] for b in p):
                self._tunggu_stok(a, p)
            else:
                self.layani(a, p)
            return
        t = self._tombol_terlihat(a) if self.hp.game_di_depan() else None
        if t:
            self._asing_sejak = None
            self._tekan_tombol(t)
            return
        if p is None and self.tagih.sisa(a):
            return
        if p is None:
            self.status = "layar tidak dikenal"
            self.terakhir = a
            kini = self.jam.time()
            if self._asing_sejak is None:
                self._asing_sejak = [kini, False]
            lama = kini - self._asing_sejak[0]
            if lama > 12 and not self._asing_sejak[1]:
                self._asing_sejak[1] = True
                j = self.harian.jam(a)
                self.catat("ada layar yang belum dikenal bot, cek HP" + (", jam game %02d.%02d" % divmod(j, 60) if j else "") +
                           f", terakhir di {self.konteks}", True)
        else:
            self._asing_sejak = None
            self.status = "menunggu pembeli"
            if p:
                self._catat_diam(a, "pesanan terbaca sudah lengkap tapi tidak berganti",
                                 ", ".join(f"{b['nama'] or '?'} {b['jumlah'] or '?'}" for b in p))
            else:
                self._diam = [None, 0.0, False]
            kini = self.jam.time()
            if p == [] and self._sepi is None:
                self._sepi = kini
            # Kertas juga kosong sesaat di antara dua pembeli. Urusan yang lama tunggu yang benar-benar
            # sepi, kecuali warungnya ramai terus sampai semenit.
            if p == [] and (kini - self._sepi > SEPI or kini - self._cek_stok > 60) and kini - self._cek_stok > 3:
                self._cek_stok = kini
                if self.promosi.coba(a):
                    return
                if self.energi.perlu(a):
                    self.energi.kerja()
                    return
                if self.belanja.perlu(a):
                    self.belanja.kerja()
                    return
                if self.harga.perlu(a):
                    self.harga.kerja(self.harga.salah(a))
                    return
                if self.tagih.perlu(a):
                    self.tagih.kerja(a)
                    return
                if self._hafalkan_rak(a):
                    return
        self.jam.sleep(self.cfg["jeda_nganggur"])

    def aman(self):
        """langkah() yang tidak bisa mematikan bot."""
        try:
            self.langkah()
            self._pesan_error, self._galat = None, None
        except HPError as e:
            self.status = "gangguan: " + str(e)
            if str(e) != self._pesan_error:
                self._pesan_error = str(e)
                self.catat(self.status, True)
            self.jam.sleep(3)
        except Exception as e:
            # Satu layar yang bikin salah hitung tidak boleh menghentikan semuanya: catat tempatnya, lalu lanjut.
            j = traceback.extract_tb(e.__traceback__)[-1]
            pesan = f"{type(e).__name__}: {e} ({os.path.basename(j.filename)} baris {j.lineno})"
            self._modul_akhir, self.status = None, "ada galat, dilanjutkan"
            if pesan != self._pesan_error:
                self._pesan_error = pesan
                self.catat("galat, bot tetap jalan: " + pesan, True)
            # Dari awal tidak pernah berhasil sekali pun: versinya memang rusak, biar aplikasinya mengembalikan yang lama.
            if self._galat is not None:
                self._galat += 1
                if self._galat >= 20:
                    raise
            self.jam.sleep(1)
