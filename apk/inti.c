/* Menjalankan Python di dalam proses :bot. */
#include <dlfcn.h>
#include <fcntl.h>
#include <jni.h>
#include <stdlib.h>
#include <unistd.h>

JNIEXPORT jint JNICALL Java_id_warungbot_app_Bot_python(JNIEnv *e, jclass k, jstring py, jstring rumah, jstring catatan,
                                                        jstring naskah, jstring bot) {
    const char *c = (*e)->GetStringUTFChars(e, catatan, 0);
    int f = open(c, O_WRONLY | O_CREAT | O_TRUNC, 0600);
    if (f >= 0) { dup2(f, 1); dup2(f, 2); close(f); }
    const char *p = (*e)->GetStringUTFChars(e, py, 0), *r = (*e)->GetStringUTFChars(e, rumah, 0);
    setenv("PYTHONHOME", p, 1);
    setenv("PYTHONUNBUFFERED", "1", 1);
    setenv("PYTHONUTF8", "1", 1);
    setenv("PYTHONDONTWRITEBYTECODE", "1", 1);
    setenv("HOME", r, 1);
    setenv("TMPDIR", r, 1);
    setenv("WARUNGBOT_APK", "1", 1);
    void *l = dlopen("libpython3.14.so", RTLD_NOW | RTLD_GLOBAL);
    int (*utama)(int, char **) = l ? (int (*)(int, char **))dlsym(l, "Py_BytesMain") : 0;
    if (!utama) { dprintf(2, "%s\n", dlerror()); return 4; }
    char *arg[] = {"python", (char *)(*e)->GetStringUTFChars(e, naskah, 0), (char *)(*e)->GetStringUTFChars(e, bot, 0), 0};
    return utama(3, arg);
}
