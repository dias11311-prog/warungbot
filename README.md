# WarungBot

Melayani pembeli otomatis di Warung Life Simulator. Untuk Android root, layar 2400x1080. Bisa sebagai aplikasi (APK) atau lewat Termux.

## Pasang

    curl -fsSL https://raw.githubusercontent.com/dias11311-prog/warungbot/main/pasang.sh | bash

Di game: Pengaturan, pilih cara melayani **Klik** (bukan Seret).

## Pakai

| Perintah | Fungsi |
|---|---|
| `warungbot cek` | Tes root dan baca layar, tidak mengetuk apa pun |
| `warungbot` | Jalankan. Berhenti: Ctrl+C |
| `warungbot update` | Ambil versi terbaru, setelan pribadi tetap |

Volume Atas 2x cepat = jeda / lanjut (ganti lewat `tombol_jeda`: `atas` / `bawah`). Panel: http://127.0.0.1:8765

Di panel ada saklar per fitur, saklar per minigame, target stok, dan batas energi. Semuanya langsung berlaku dan tetap
tersimpan setelah update. Yang dimatikan tidak disentuh bot, kamu yang main. Supaya ada ikonnya di layar utama: buka panel
di Chrome, menu titik tiga, **Tambahkan ke layar utama**. Menyalakan bot dari mati tetap lewat Termux.

## APK

Python dan numpy sudah di dalamnya, jadi Termux tidak dipakai. Butuh Android 8 ke atas, ARM64, root. Setelan dan tombol
ajaran dari Termux disalin sekali saat izin root pertama diberikan. Jangan jalankan dua-duanya bersamaan.

- **Update bot** (tab Catatan) mengambil cabang `main` repo ini. Versi hanya dipasang kalau nomor `VERSI` di `warungbot.py`
  lebih besar, jadi naikkan nomornya tiap rilis. Versi baru yang gagal jalan dikembalikan sendiri.
- **Pakai versi lama** ada di tab yang sama, dan di menu saat ikon aplikasi ditahan.
- Rangkanya (`apk/`) jarang berubah. Kalau bot butuh rangka baru, naikkan `rangka` dan `Paket.RANGKA`, lalu bagikan APK baru
  yang ditandatangani kunci yang sama. Kunci tidak disimpan di repo.
- Merakit: lihat baris pertama `apk/bangun.sh`. Naikkan `--version-code` di situ tiap APK baru dibagikan.

## Kirim rekaman layar

`warungbot daftar`: cuplikan tiap 10 detik, 8 menit per gambar, di Pictures/daftar.

`warungbot video`: pilih rekaman, hasilnya potongan 3 menit di Movies/kecil.

## Yang otomatis

- Layani pembeli, termasuk pesanan dua kolom dan konter pulsa. Barang yang masih terkunci sudah dikenali: langsung dilayani begitu kebuka.
- Pembeli minta ngutang: tombol biru **CICIL 0%** (DANA) kalau ada, kalau tidak **Kasih utang** di buku.
- Restock begitu ada barang yang stoknya sampai `restock_batas`. Yang diisi HANYA barang yang sudah sampai batas itu,
  sampai TOTAL stoknya `restock_jumlah` (stok 4 beli 11). Barang lain dibiarkan.
  Sekali tiap hari game, barang yang promonya 15% ke atas ditambah `restock_promo_harian` (15) asal stoknya di bawah `restock_promo_maks` (40).
  Sesudah itu barang promo diisi lagi hanya kalau stoknya sampai batas.
  Mau yang hampir habis sekalian ikut supaya hemat ongkir: isi `restock_ikut`.
  Daftar belanja selalu digulung ke paling atas, sebelum mengisi keranjang dan sebelum checkout.
  Digeser satu baris demi satu baris dan tiap kartu dicentang, jadi tidak ada barang yang terlewat. Ketukannya langsung ke layar
  sentuh (sekitar 10 kali sedetik); kalau tidak sampai ke game, bot kembali ke cara biasa.
  Selama kurirnya di jalan bot tidak belanja lagi (paling lama `restock_tunggu_kurir` detik), supaya tidak bolak-balik cuma menambah satu-dua.
  Roti dan Jamu kunyit asam tidak dijual di Belanja Online, jadi harus kamu isi sendiri; kalau menipis, bot menulisnya di Catatan.
  Tidak ada batas berapa kali restock sehari. Kalau gagal, dicoba lagi belasan detik kemudian, paling lama 5 menit (uang kurang: 10 menit).
  Barang yang sudah diurus tidak membuka HP lagi sampai stoknya bertambah. Yang ternyata tidak bisa dibeli dicek lagi sesudah 5, 10, 20, lalu tiap 30 menit.
  Tidak menunggu sepi: jam game berhenti selama HP terbuka, jadi belanja juga jalan selagi ada pembeli.
  Pesanan yang tertulis HABIS dilengkapi begitu kurir datang.
  Paling banyak memakai 90% uang. Uang sedikit: tiap barang dapat 10 dulu.
- Pembeli datang soal utang: selalu **Tagih penuh**.
- Utang lewat janji: sekali tiap hari di game, waktu sepi, bot membuka Buku Hutang, menekan cap merah **Tagih!**, lalu selalu
  **Tagih halus**. Bukunya tidak digulung; tidak ada **Tagih!** berarti langsung ditutup.
- Ojek: kamu yang memilih order, bot yang menyetir. Mau nyetir sendiri: matikan saklar **Auto ojek** di tab Luar, bisa juga di tengah jalan. Menghindari lubang, polisi tidur, mobil dan motor, mengambil koin yang
  jalurnya aman, dan mengerem hanya kalau tidak ada celah. Cara menyetir diganti ke Analog kalau masih Geser.
  Layarnya dilihat lewat aliran `screenrecord` (jauh lebih cepat dari `screencap`), dan kembali ke `screencap` kalau HP-nya
  tidak bisa. Yang dipakai tertulis di Catatan sesudah tiap perjalanan: `lewat aliran` atau `lewat screencap`.
- Bensin ojek dibeli sendiri hanya kalau tangkinya benar-benar kosong, karena sekali beli langsung penuh.
- Preman minta uang keamanan: selalu **Saya akan lawan!**, lalu bot yang menangkis dan memukul. Menang memakan banyak energi.
- Minigame tip: Hitung Kembalian Kilat, Bungkus Rapi, dan Tebak Pesanan Langganan.
- Adu Laris mode peringkat. Bawaannya mati: saklarnya di tab Main, kecepatan kliknya di tab Angka. Mode latihan kamu yang main.
- Cek QRIS: menyeret HP pembeli ke kode QR, lalu menolak bukti yang gagal, beda nominal, beda nama toko (walau cuma satu huruf), atau bukan hari ini. Alasannya ditulis di Catatan.
- Pesanan borongan langsung diterima (bisa dimatikan di panel).
- Harga jual: label rak yang hijau (kemurahan) atau oranye (kemahalan) disamakan dengan harga pasaran atau disarankan,
  lewat HP > Harga Jual. Popup **Pembeli mengeluh**: tekan **Oke, aku cek**, lalu semua harga diperiksa.
- Popup "Stok belum cukup": bot belanja lewat HP, lalu menunggu kurir.
- Kerja sampingan: nasi kotak, bikin rengginang, bagi sembako, gosok sajadah, pel Wipol, cuci piring, telusuri noda, packing pesanan, antar pesanan, angkut material, laundry Mba Giska, panen padi, kebun buah, dan ngojol.
  Panen padi: yang kuning disabet, garisnya diputus di padi hijau (-1). Kebun: berhenti sendiri kalau tasnya penuh.
  Angkut material: ketukannya ditulis langsung ke layar sentuh supaya telatnya tetap. Kalau tidak sampai ke game,
  bot kembali ke cara biasa. Tiap sak dicatat di panel: `semen jatuh +8 piksel dari tengah`.
  Laundry: sesudah semua baju diseret, layarnya dilihat lagi dan yang ketinggalan langsung diseret ulang.
  Daftar yang urutannya berubah-ubah dibaca ulang tiap langkah. Hanya yang gratis hari itu; kalau pilihannya
  bukan soal kerja (misalnya ajakan Jumatan), kamu yang pilih. Upahnya kamu yang pilih: terima biasa atau tonton iklan untuk 2x.
- Jalan TIDAK otomatis: kamu yang menggerakkan Pak Misran, menekan "Ikuti", keluar-masuk warung, dan tidur.
- Sapa warga: begitu tombol "Sapa" muncul langsung ditekan. Yang sudah diajak ngobrol tidak disapa lagi
  sampai tanggal game berganti, juga setelah bot dimatikan lalu dinyalakan lagi.
- Iklan yang kamu buka sendiri (misalnya "Potongan harga"): ditunggu sampai garis biru di bawah penuh,
  lalu X aslinya dipencet. Kalau terlempar ke Play Store, bot pencet kembali. X palsu yang digambar di dalam
  iklan dilewati. Tanda skip (segitiga + garis, kadang bertulisan "Buka toko") juga dipencet, di kiri maupun
  kanan. Satu-satunya iklan yang dimulai bot adalah Promosi Warung, kalau tombolnya bertulisan PROMOSI (sebelum jam 15.00). Bot tidak memencet "Instal". X yang bentuknya belum dikenal disimpan sebagai `iklan-tanpa-x`.
- Sewa kios: langsung dibayar. Kalau uangnya kurang, baru pilih bayar nanti (tanpa denda) lalu kirim notifikasi.
- Energi 38% ke bawah selagi di warung: ngopi, lalu makan mi rebus.
- Tombol **Buka Warung** ditekan sendiri saat sudah jam buka.
- Mancing. Bulatan emas/kuning/pink di air diincar duluan, kalau tidak ada baru bayangan hitam.
  Pengenalan yang emas diukur dari rekaman asli. Ikannya cuma memberi sekitar 0,36 detik untuk ditarik, jadi
  layarnya dibaca dua kali lebih rapat dan ditekan langsung lewat layar sentuh. HP yang sedang berat tetap bisa telat.
  Bulatan di luar jangkauan tidak dilempari; bot menunggu sampai masuk jangkauan.
  Selagi membidik, bot membaca letak cincinnya, menggeser jari sampai lurus ke bulatan, lalu melepas saat jaraknya pas.
  Kalau semua bulatan di luar jangkauan, ditunggu dulu supaya energinya tidak terbuang.
  Begitu tulisan ketuk muncul langsung ditekan. "Lanjut" di hasil mancing tidak pernah ditekan bot.
  Di tampilan baru, layar bidiknya sudah diukur; layar gigit dan tarik dihitung dari letak lama.

## Yang belum

Misi utama (kirim uang), cerita warga, bayar utang lewat DANA. Bot tidak menyimpan foto layar:
kalau ada layar yang belum dikenal, kirim screenshot sendiri.

## Setelan

Paling gampang lewat panel. Untuk yang tidak ada di panel, buat `~/.warungbot/config.json` berisi yang mau diubah saja, contoh `{"jeda_ketuk": 0.2}`.

| Kunci | Arti |
|---|---|
| `jeda_ketuk` | Jeda antar ketukan waktu melayani warga, 0.05 sampai 3 detik (bawaan 0.12). Naik sendiri kalau ada ketukan hilang |
| `tahan_ms` | Lama jari menekan. Naikkan ke 120 kalau ketukan sering tidak masuk |
| `tunggu_konfirmasi` | Batas menunggu angka naik sebelum ketuk ulang (detik) |
| `restock` | `false` untuk mematikan belanja otomatis |
| `restock_batas` | Belanja begitu ada barang yang stoknya tinggal segini atau kurang (5) |
| `restock_ikut` | Barang lain ikut diisi kalau stoknya tinggal segini atau kurang. 0 = tidak ikut (0) |
| `restock_promo_harian` | Tambahan untuk tiap barang promo 15% ke atas, sekali tiap hari game. 0 = mati (15) |
| `restock_promo_maks` | Promo itu hanya dibeli kalau stoknya di bawah ini (40) |
| `restock_jumlah`, `restock_diskon_kecil`, `restock_diskon_besar` | Stok yang dituju (15, promo 10%: 15, promo 15% ke atas: 20) |
| `restock_maks_persen_uang` | Batas uang sekali belanja (90) |
| `utang`, `minigame` | `false` untuk tidak menekan popup itu |
| `tagih` | `false` supaya bot tidak membuka Buku Hutang untuk menagih yang telat |
| `isi_bensin` | `false` supaya bensin ojek tidak dibeli sendiri |
| `tagih_penuh` | `false` supaya kamu sendiri yang memilih tagih atau ikhlaskan |
| `lawan_preman` | `false` supaya bot tidak melawan preman |
| `iklan_tutup` | `false` untuk tidak menutup iklan |
| `promosi` | `false` untuk tidak menyalakan Promosi Warung lewat iklan |
| `utang_dana` | `false` supaya utang selalu dicatat di buku |
| `adu_peringkat` | `true` supaya bot juga main di mode peringkat |
| `adu_jeda` | Jeda antar ketukan di Adu Laris peringkat, 0.05 sampai 5 detik (bawaan 0.35) |
| `borongan` | `false` untuk tidak menerima pesanan borongan sendiri |
| `harga` | `false` supaya harga jual tidak diubah bot |
| `bayar_sewa` | `false` supaya kamu sendiri yang memilih saat sewa kios atau cicilan motor ditagih |
| `melayani` | `false` supaya bot tidak melayani pembeli |
| `game_mati` | Minigame yang tidak dimainkan bot, contoh `["angkut"]` |
| `sampingan` | `false` untuk mematikan kerja sampingan |
| `sampingan_kelipatan` | Berhenti di sekian kali target (2 = bonus penuh) |
| `upah_otomatis` | `true` supaya bot langsung menerima upah biasa |
| `energi_min` | Ngopi/makan di energi segini. `0` = mati |
| `jam_tutup` | Lewat jam ini (jam di dalam game) tombol Buka Warung tidak ditekan lagi sampai besok (18.30). Bulan puasa (Maret di game) otomatis sampai 20.00 |
| `energi_min_kerja` | Tawaran kerja ditolak di bawah energi segini (20) |
| `sapa_warga` | `false` untuk tidak menyapa warga |
| `buka_warung` | `false` untuk tidak membuka warung sendiri |
| `mancing` | `false` supaya bot tidak ikut memancing |
| `mancing_energi_min` | Berhenti mancing di energi segini (20) |
| `mancing_geser_detik` | Lemparan kejauhan: isi -0.1. Kurang jauh: 0.1 |
| `mode` | `klik` atau `seret` |

## Kalau game berubah

- Tata letak bergeser: blok TATA LETAK di `baca.py`.
- Minigame pindah letak: `tampilan.py` (gambar baru dipetakan ke letak lama, ketukan dibalik), judulnya `dev/judul_baru.py`.
- Barang baru: tambah nama di `dev/buat_template.py`, jalankan ulang.
- Alur melayani: `mesin.py`. Minigame: `minigame.py`, `mancing.py`, `sampingan.py`, `angkut.py`, `lawan.py` (preman dan tebak pesanan), `laundry.py`, `padi.py`, `ojek.py`. Menagih utang: `tagih.py`. Sapa warga: `harian.py`. Restock: `belanja.py`. Iklan: `iklan.py`. Akses HP: `hp.py`.
- Tulisan tombol dan angka: `dev/panen.py`.
- Tes: `python dev/tes.py <folder screenshot> nunito-700.ttf`
