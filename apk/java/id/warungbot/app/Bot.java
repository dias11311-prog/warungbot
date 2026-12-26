package id.warungbot.app;

import android.app.*;
import android.content.Context;
import android.content.Intent;
import android.os.*;
import android.os.Process;
import java.io.*;

/** Layanan latar depan yang menjalankan bot. */
public class Bot extends Service {
    static final String MATI = "mati";
    private static final int NOTIF = 1;
    private boolean jalan;

    static native int python(String py, String rumah, String catatan, String naskah, String bot);

    static File rumah(Context c) { File f = new File(c.getFilesDir(), "rumah"); f.mkdirs(); return f; }
    static Paket paket(Context c) { return new Paket(new File(c.getFilesDir(), "bot")); }

    @Override public IBinder onBind(Intent i) { return null; }

    @Override public int onStartCommand(Intent i, int f, int id) {
        startForeground(NOTIF, notif());
        if (i != null && MATI.equals(i.getAction())) { akhiri(); return START_NOT_STICKY; }
        if (!jalan) { jalan = true; new Thread(null, this::kerja, "python", 8 << 20).start(); }
        return START_STICKY;
    }

    private Notification notif() {
        NotificationManager n = getSystemService(NotificationManager.class);
        n.createNotificationChannel(new NotificationChannel("bot", "Bot jalan", NotificationManager.IMPORTANCE_LOW));
        PendingIntent buka = PendingIntent.getActivity(this, 0, new Intent(this, Utama.class), PendingIntent.FLAG_IMMUTABLE);
        PendingIntent mati = PendingIntent.getService(this, 1, new Intent(this, Bot.class).setAction(MATI), PendingIntent.FLAG_IMMUTABLE);
        return new Notification.Builder(this, "bot").setSmallIcon(R.drawable.kecil).setContentTitle("WarungBot nyala")
                .setContentText("Pencet untuk buka panel").setContentIntent(buka).setOngoing(true)
                .addAction(new Notification.Action.Builder(null, "Matikan", mati).build()).build();
    }

    private void kerja() {
        File r = rumah(this);
        Paket p = paket(this);
        String pesan = null;
        try {
            Siapkan.semua(this);
            File bot = p.aktif();
            if (bot == null) throw new IOException("bot belum terpasang");
            if (p.belumTeruji()) new Handler(Looper.getMainLooper()).postDelayed(p::teruji, 60_000);
            System.loadLibrary("inti");
            int k = python(new File(getFilesDir(), "python").getPath(), r.getPath(), new File(r, "keluaran.txt").getPath(),
                    new File(getFilesDir(), "python/jalan.py").getPath(), bot.getPath());
            if (k >= 3 && p.belumTeruji() && p.kembali())
                pesan = "Versi baru gagal jalan, jadi dikembalikan ke VERSI " + Paket.versi(p.aktif()) + ". Nyalakan lagi.";
            else if (Paket.baca(new File(r, "pesan")).isEmpty()) pesan = "Bot berhenti sendiri (kode " + k + ").";
        } catch (Throwable e) {
            pesan = "Gagal menyiapkan bot: " + e.getMessage();
        }
        try { if (pesan != null) Paket.tulis(new File(r, "pesan"), pesan); } catch (IOException e) { /* tidak fatal */ }
        new Handler(Looper.getMainLooper()).post(this::akhiri);
    }

    private void akhiri() {
        stopForeground(true);
        stopSelf();
        new Handler(Looper.getMainLooper()).postDelayed(() -> Process.killProcess(Process.myPid()), 300);
    }
}
