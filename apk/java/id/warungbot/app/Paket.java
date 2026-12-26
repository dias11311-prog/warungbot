package id.warungbot.app;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.regex.*;
import java.util.zip.*;

/** Versi bot yang terpasang: satu yang aktif, satu cadangan. Tidak memakai Android supaya bisa diuji di komputer. */
class Paket {
    /** Naikkan kalau rangka APK berubah. Bot yang butuh rangka lebih baru menulis angkanya di berkas `rangka`. */
    static final int RANGKA = 1;
    static final String[] WAJIB = {"warungbot.py", "mesin.py", "hp.py", "saklar.py", "panel.html", "config.json", "bawaan.npz", "template.npz"};
    final File akar;

    Paket(File akar) { this.akar = akar; }

    static String baca(File f) {
        try { return new String(Files.readAllBytes(f.toPath()), StandardCharsets.UTF_8).trim(); } catch (IOException e) { return ""; }
    }

    static void tulis(File f, String s) throws IOException {
        File t = new File(f.getPath() + ".baru");
        Files.write(t.toPath(), s.getBytes(StandardCharsets.UTF_8));
        if (!t.renameTo(f)) throw new IOException("gagal menulis " + f.getName());
    }

    static void hapus(File f) {
        File[] isi = Files.isSymbolicLink(f.toPath()) ? null : f.listFiles();
        if (isi != null) for (File g : isi) hapus(g);
        f.delete();
    }

    /** Bongkar zip. `kupas`: buang folder teratas, seperti di zip dari GitHub. */
    static void bongkar(InputStream m, File tujuan, boolean kupas) throws IOException {
        String dasar = tujuan.getCanonicalPath() + File.separator;
        byte[] b = new byte[1 << 16];
        long jumlah = 0;
        try (ZipInputStream z = new ZipInputStream(new BufferedInputStream(m))) {
            for (ZipEntry e; (e = z.getNextEntry()) != null; ) {
                String n = e.getName();
                if (kupas) n = n.substring(n.indexOf('/') + 1);
                if (n.isEmpty() || e.isDirectory()) continue;
                File f = new File(tujuan, n);
                if (!f.getCanonicalPath().startsWith(dasar)) throw new IOException("zip tidak wajar");
                f.getParentFile().mkdirs();
                try (OutputStream o = new FileOutputStream(f)) {
                    for (int k; (k = z.read(b)) > 0; ) {
                        if ((jumlah += k) > 300L << 20) throw new IOException("zip terlalu besar");
                        o.write(b, 0, k);
                    }
                }
            }
        }
    }

    File folder(String penunjuk) {
        String n = baca(new File(akar, penunjuk));
        File f = new File(akar, n);
        return !n.isEmpty() && f.isDirectory() ? f : null;
    }

    File aktif() { return folder("aktif"); }
    File lama() { return folder("lama"); }

    static int versi(File bot) {
        if (bot == null) return 0;
        Matcher c = Pattern.compile("\"VERSI (\\d+)").matcher(baca(new File(bot, "warungbot.py")));
        return c.find() ? Integer.parseInt(c.group(1)) : 0;
    }

    /** Pasang versi dari zip; versi yang aktif jadi cadangan. False kalau versinya tidak lebih baru. */
    boolean pasang(InputStream zip, boolean kupas) throws IOException {
        File baru = new File(akar, "v" + System.currentTimeMillis());
        akar.mkdirs();
        try {
            bongkar(zip, baru, kupas);
            for (String n : WAJIB) if (new File(baru, n).length() == 0) throw new IOException("berkas " + n + " tidak lengkap");
            String r = baca(new File(baru, "rangka"));
            if (!r.isEmpty() && Integer.parseInt(r) > RANGKA) throw new IOException("versi ini butuh APK baru. Pasang APK terbaru dulu");
            if (versi(baru) <= versi(aktif())) return false;
            hapus(new File(baru, "apk"));
            hapus(new File(baru, "dev"));
            File dulu = aktif();
            if (dulu != null) tulis(new File(akar, "lama"), dulu.getName());
            tulis(new File(akar, "uji"), baru.getName());
            tulis(new File(akar, "aktif"), baru.getName());
            baru = null;
            bersihkan();
            return true;
        } catch (NumberFormatException e) {
            throw new IOException("berkas rangka rusak");
        } finally {
            if (baru != null) hapus(baru);
        }
    }

    private void bersihkan() {
        File a = aktif(), l = lama();
        File[] isi = akar.listFiles();
        if (isi != null) for (File f : isi) if (f.isDirectory() && !f.equals(a) && !f.equals(l)) hapus(f);
    }

    /** Tukar versi aktif dengan cadangannya. */
    boolean kembali() throws IOException {
        File a = aktif(), l = lama();
        if (l == null) return false;
        tulis(new File(akar, "aktif"), l.getName());
        if (a != null) tulis(new File(akar, "lama"), a.getName());
        new File(akar, "uji").delete();
        return true;
    }

    /** Versi aktif baru dipasang dan belum pernah terbukti jalan. */
    boolean belumTeruji() { return !baca(new File(akar, "uji")).isEmpty(); }
    void teruji() { new File(akar, "uji").delete(); }
}
