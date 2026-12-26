#!/bin/bash
# Merakit APK. Pakai: SDK=... KUNCI=warungbot.jks SANDI=... BAHAN=folder-unduhan apk/bangun.sh [arm64-v8a|x86_64]
# SDK perlu build-tools;35.0.0, platforms;android-34, ndk;27.3.13750724. BAHAN diunduh sendiri kalau belum ada.
set -euo pipefail
ABI="${1:-arm64-v8a}"
cd "$(dirname "$0")"
PY=3.14.8-0 NP=2.6.0rc1 BT="$SDK/build-tools/35.0.0" JAR="$SDK/platforms/android-34/android.jar"
CC="$(ls -d "$SDK"/ndk/27.3.13750724/toolchains/llvm/prebuilt/*/bin)"
H="$PWD/hasil/$ABI"; rm -rf "$H"; mkdir -p "$H"/{res,kelas,java,isi/assets,isi/lib/$ABI,py/lib/python3.14/site-packages} "$BAHAN"
ambil() { [ -s "$BAHAN/$2" ] || curl -fsSL "$1" -o "$BAHAN/$2"; echo "$3  $BAHAN/$2" | sha256sum -c --quiet; }

M=https://repo1.maven.org/maven2/com/chaquo/python/target/$PY
W="numpy-$NP-cp314-cp314-android_24_${ABI//-/_}.whl"
. ./bahan.txt
ambil "$M/target-$PY-$ABI.zip" "target-$PY-$ABI.zip" "$(eval echo \$PY_${ABI//-/_})"
ambil "$M/target-$PY-stdlib.zip" "target-$PY-stdlib.zip" "$PY_stdlib"
ambil "$(curl -fsSL https://pypi.org/pypi/numpy/$NP/json | grep -o "https://[^\"]*$W" | head -1)" "$W" "$(eval echo \$NP_${ABI//-/_})"

L="$H/py/lib/python3.14"
unzip -q "$BAHAN/target-$PY-stdlib.zip" -d "$L"
unzip -q "$BAHAN/target-$PY-$ABI.zip" "jniLibs/*" "lib-dynload/*" -d "$H/target"
mkdir -p "$L/lib-dynload"; cp "$H/target/lib-dynload/$ABI/"* "$L/lib-dynload/"
cp "$H/target/jniLibs/$ABI/"*.so "$H/isi/lib/$ABI/"
unzip -q "$BAHAN/$W" -d "$L/site-packages"
find "$L" -depth -type d \( -name tests -o -name test -o -name idlelib -o -name ensurepip -o -name turtledemo -o -name f2py -o -name __pycache__ \) -exec rm -rf {} +
find "$L" \( -name '*_tests*.so' -o -name '*.pyi' -o -name '*.h' -o -name '*.a' \) -delete
find "$L" "$H/isi/lib" -name '*.so' -exec "$CC/llvm-strip" --strip-unneeded {} +
cp jalan.py "$H/py/"
(cd "$H/py" && zip -qr9 "$H/isi/assets/python.zip" .)
(cd .. && zip -q9 "$H/isi/assets/bot.zip" *.py *.npz panel.html panel.webmanifest panel-sw.js ikon.png config.json rangka LISENSI-ASET.txt)

A=aarch64; [ "$ABI" = x86_64 ] && A=x86_64
"$CC/$A-linux-android26-clang" -shared -O2 -Wall -Wl,-z,max-page-size=16384 -Wl,-soname,libinti.so -o "$H/isi/lib/$ABI/libinti.so" inti.c -ldl

"$BT/aapt2" compile --dir res -o "$H/res.zip"
"$BT/aapt2" link -I "$JAR" --manifest AndroidManifest.xml --java "$H/java" --min-sdk-version 26 --target-sdk-version 33 \
  --version-code "$(cat ../rangka)" --version-name "$(cat ../rangka)" -o "$H/dasar.apk" "$H/res.zip"
javac -nowarn -Xlint:-options -source 8 -target 8 -classpath "$JAR" -d "$H/kelas" "$H/java/id/warungbot/app/R.java" java/id/warungbot/app/*.java
"$BT/d8" --release --min-api 26 --lib "$JAR" --output "$H/isi" $(find "$H/kelas" -name '*.class')
(cd "$H/isi" && zip -qr0 "$H/dasar.apk" assets && zip -qr9 "$H/dasar.apk" classes.dex lib)
"$BT/zipalign" -f -p 4 "$H/dasar.apk" "$H/rata.apk"
"$BT/apksigner" sign --ks "$KUNCI" --ks-pass "pass:$SANDI" --out "hasil/warungbot-$ABI.apk" "$H/rata.apk"
rm -rf "$H"; ls -la "hasil/warungbot-$ABI.apk"
