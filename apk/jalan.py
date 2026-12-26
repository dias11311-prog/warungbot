"""Pintu masuk bot di dalam APK: python jalan.py <folder bot>. Kode keluar 3 = versi bot ini rusak."""
import io
import os
import subprocess
import sys
import tarfile
import traceback

RUMAH = os.path.expanduser("~")
FOLDER = os.path.join(RUMAH, ".warungbot")
TERMUX = "/data/data/com.termux/files/home/.warungbot"


def pindahan():
    """Sekali saja: salin setelan dan tombol ajaran dari WarungBot di Termux."""
    tanda = os.path.join(RUMAH, "sudah-pindah")
    if os.path.exists(tanda):
        return
    try:
        r = subprocess.run(["su", "-c", f"id; cd {TERMUX} && PATH=/system/bin:$PATH tar -cf - --exclude tangkapan ."],
                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=60).stdout
    except (OSError, subprocess.TimeoutExpired):
        return
    siapa, _, d = r.partition(b"\n")
    if b"uid=0" not in siapa:
        return                                      # belum ada izin root: coba lagi lain kali
    if d and not os.path.exists(os.path.join(FOLDER, "config.json")):
        try:
            with tarfile.open(fileobj=io.BytesIO(d)) as t:
                t.extractall(FOLDER, filter="data")
            print("setelan dari Termux disalin")
        except (tarfile.TarError, OSError) as e:
            return print("setelan Termux gagal disalin:", e)
    open(tanda, "w").close()


def pesan(t):
    with open(os.path.join(RUMAH, "pesan"), "w") as f:
        f.write(t)


def main():
    bot = sys.argv[1]
    sys.stdout = sys.stderr = open(1, "w", buffering=1, closefd=False)      # Python di Android menulis ke logcat
    os.environ["PATH"] = os.environ.get("PATH", "/system/bin") + ":/sbin:/system/xbin:/debug_ramdisk:/su/bin"
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "2")
    pesan("")
    pindahan()
    sys.path.insert(0, bot)
    sys.argv = ["warungbot.py"]
    try:
        import warungbot
        warungbot.main()
    except SystemExit as e:
        if isinstance(e.code, str):
            pesan(e.code)
        raise
    except BaseException as e:
        traceback.print_exc()
        pesan(f"Bot berhenti karena galat: {type(e).__name__}: {e}")
        sys.exit(3)


main()
