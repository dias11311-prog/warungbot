package id.warungbot.app;

import android.content.Context;
import java.io.*;

/** Mengeluarkan Python dan bot bawaan dari APK, sekali untuk tiap APK yang dipasang. */
class Siapkan {
    static synchronized void semua(Context c) throws IOException {
        File tanda = new File(c.getFilesDir(), "tanda"), py = new File(c.getFilesDir(), "python");
        String cap;
        try { cap = "" + c.getPackageManager().getPackageInfo(c.getPackageName(), 0).lastUpdateTime; }
        catch (android.content.pm.PackageManager.NameNotFoundException e) { throw new IOException(e); }
        if (cap.equals(Paket.baca(tanda))) return;
        File baru = new File(c.getFilesDir(), "python.baru");
        Paket.hapus(baru);
        try (InputStream m = c.getAssets().open("python.zip")) { Paket.bongkar(m, baru, false); }
        Paket.hapus(py);
        if (!baru.renameTo(py)) throw new IOException("ruang penyimpanan tidak cukup?");
        Paket p = Bot.paket(c);
        try (InputStream m = c.getAssets().open("bot.zip")) { p.pasang(m, false); }
        if (p.lama() == null) p.teruji();
        Paket.tulis(tanda, cap);
    }
}
