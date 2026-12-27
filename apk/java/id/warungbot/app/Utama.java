package id.warungbot.app;

import android.Manifest;
import android.app.*;
import android.content.*;
import android.os.*;
import android.webkit.*;
import java.io.*;
import java.net.*;
import org.json.*;

/** Jendela panel. Panelnya halaman yang sama dengan di Termux, ditambah tombol nyala, mati, dan update. */
public class Utama extends Activity {
    static final String PANEL = "http://127.0.0.1:8765/";
    static final String ZIP = "https://codeload.github.com/dias11311-prog/warungbot/zip/refs/heads/main";
    static final String GAME = "com.neopawstudio.warunglife";
    private WebView web;
    private final Jembatan jembatan = new Jembatan();
    private volatile String sibuk = "Menyiapkan aplikasi", kabar = "", termuat = "";

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        if (Build.VERSION.SDK_INT >= 33) requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, 1);
        web = new WebView(this);
        web.setBackgroundColor(getColor(R.color.halaman));
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(false);
        web.addJavascriptInterface(jembatan, "WarungApp");
        web.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView w, WebResourceRequest r) { return !r.getUrl().toString().equals(PANEL); }

            /* Halaman panel dibaca dari berkas, jadi tetap terbuka saat botnya mati. */
            @Override public WebResourceResponse shouldInterceptRequest(WebView w, WebResourceRequest r) {
                if (!r.getUrl().toString().equals(PANEL)) return null;
                try { return new WebResourceResponse("text/html", "utf-8", new FileInputStream(new File(Bot.paket(Utama.this).aktif(), "panel.html"))); }
                catch (IOException | RuntimeException e) { return null; }
            }
        });
        setContentView(web);
        web.loadDataWithBaseURL(null, "<body style='background:#eff2ef;color:#152019;font:18px sans-serif;padding:24px'>Menyiapkan WarungBot&hellip;", "text/html", "utf-8", null);
        Intent i = getIntent();
        latar(() -> {
            Siapkan.semua(this);
            muat();
            sibuk = "";
            onNewIntent(i);
        });
    }

    /* Pintasan di ikon: jalan pulang kalau panel versi baru rusak dan tombolnya tidak bisa dipencet. */
    @Override protected void onNewIntent(Intent i) {
        if ("id.warungbot.app.KEMBALI".equals(i.getAction())) jembatan.kembali();
    }

    @Override protected void onDestroy() { web.destroy(); super.onDestroy(); }

    private interface Tugas { void jalan() throws Exception; }

    private void latar(Tugas t) {
        new Thread(() -> {
            try { t.jalan(); } catch (Exception e) { kabar = "Gagal: " + (e.getMessage() == null ? e.toString() : e.getMessage()); }
            finally { sibuk = ""; }
        }).start();
    }

    private String aktif() { File f = Bot.paket(this).aktif(); return f == null ? "" : f.getName(); }

    private void muat() { termuat = aktif(); runOnUiThread(() -> web.loadUrl(PANEL)); }

    @SuppressWarnings("deprecation")
    private boolean hidup() {
        for (ActivityManager.RunningServiceInfo i : getSystemService(ActivityManager.class).getRunningServices(100))
            if (i.service.getClassName().equals(Bot.class.getName())) return true;
        return false;
    }

    private void nyala() { startForegroundService(new Intent(this, Bot.class)); }

    private void mati() throws InterruptedException {
        if (!hidup()) return;
        startForegroundService(new Intent(this, Bot.class).setAction(Bot.MATI));
        for (int i = 0; i < 50 && hidup(); i++) Thread.sleep(100);
        Thread.sleep(500);
    }

    private void ganti(Tugas t) throws Exception {
        boolean h = hidup();
        if (h) mati();
        try { t.jalan(); } finally { if (h) nyala(); }
        muat();
    }

    class Jembatan {
        @JavascriptInterface public String info() throws JSONException {
            Paket p = Bot.paket(Utama.this);
            if (sibuk.isEmpty() && !aktif().equals(termuat)) muat();      // versi baru gagal dan sudah dikembalikan
            return new JSONObject().put("hidup", hidup()).put("versi", Paket.versi(p.aktif())).put("lama", Paket.versi(p.lama()))
                    .put("sibuk", sibuk).put("kabar", kabar).put("pesan", Paket.baca(new File(Bot.rumah(Utama.this), "pesan"))).toString();
        }

        private void mulai(String s, Tugas t) {
            synchronized (this) { if (!sibuk.isEmpty()) return; sibuk = s; kabar = ""; }
            latar(t);
        }

        @JavascriptInterface public void nyalakan() { mulai("Menyalakan bot", Utama.this::nyala); }
        @JavascriptInterface public void matikan() { mulai("Mematikan bot", Utama.this::mati); }

        @JavascriptInterface public void game() {
            Intent i = getPackageManager().getLaunchIntentForPackage(GAME);
            if (i == null) kabar = "Game tidak ditemukan di HP ini."; else startActivity(i);
        }

        @JavascriptInterface public void perbarui() {
            mulai("Mengunduh versi baru", () -> {
                File f = new File(getCacheDir(), "bot.zip");
                HttpURLConnection k = (HttpURLConnection) new URL(ZIP).openConnection();
                k.setConnectTimeout(15000);
                k.setReadTimeout(30000);
                try {
                    if (k.getResponseCode() != 200) throw new IOException("GitHub menjawab " + k.getResponseCode());
                    try (InputStream m = k.getInputStream(); OutputStream o = new FileOutputStream(f)) {
                        byte[] b = new byte[1 << 16];
                        for (int n; (n = m.read(b)) > 0; ) o.write(b, 0, n);
                    }
                } catch (UnknownHostException | SocketTimeoutException e) { throw new IOException("cek internet"); }
                finally { k.disconnect(); }
                new java.util.zip.ZipFile(f).close();        // unduhan yang terpotong ditolak di sini
                Paket p = Bot.paket(Utama.this);
                ganti(() -> {
                    try (InputStream m = new FileInputStream(f)) {
                        kabar = p.pasang(m, true) ? "Update berhasil." : "Sudah versi terbaru.";
                    } finally { f.delete(); }
                });
            });
        }

        @JavascriptInterface public void kembali() {
            mulai("Mengembalikan versi lama", () -> {
                Paket p = Bot.paket(Utama.this);
                ganti(() -> kabar = p.kembali() ? "Sudah kembali ke versi sebelumnya." : "Belum ada versi lama.");
            });
        }
    }
}
