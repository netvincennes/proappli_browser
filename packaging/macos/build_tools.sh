#!/bin/bash
# Fabrique ffmpeg, ffprobe (LGPL 2.1, sans composant GPL) et qjs pour le Mac qui exécute ce script.
#   packaging/macos/build_tools.sh DOSSIER_DE_SORTIE VERSION_MINIMALE_DE_MACOS
# Sources officielles, empreintes fixées ici (la signature GPG de ffmpeg a été vérifiée le 2026-12-27).
set -euo pipefail
out=$(mkdir -p "$1" && cd "$1" && pwd)
export MACOSX_DEPLOYMENT_TARGET=$2
work=$(mktemp -d)
jobs=$(sysctl -n hw.ncpu)
cd "$work"

get() {
  curl -fsSL --retry 4 -o "$1" "$2"
  echo "$3  $1" | shasum -a 256 -c -
  tar xf "$1"
}
get lame.tar.gz https://downloads.sourceforge.net/project/lame/lame/3.100/lame-3.100.tar.gz ddfe36cab873794038ae2c1210557ad34857a4b6bdc515785d1da9e175b1da1e
get ffmpeg.tar.xz https://ffmpeg.org/releases/ffmpeg-8.1.4.tar.xz 8155bdaf6640bfcec206d543a152832d1737a225eb64edf7d9e4f912f0f04bac
get quickjs.tar.gz https://github.com/quickjs-ng/quickjs/archive/refs/tags/v0.19.0.tar.gz 99e20b45dc75293abad3a795957de1a5302e16bdbc707c93550aaf20c9891baf

cpu=$(uname -m)
[ "$cpu" = arm64 ] && host=aarch64-apple-darwin || host=x86_64-apple-darwin
(cd lame-3.100 && ./configure --build=$host --prefix="$work/lame" --disable-shared --enable-static --disable-frontend --disable-decoder >/dev/null && make -j"$jobs" >/dev/null 2>&1 && make install >/dev/null)

# --disable-autodetect : aucune bibliothèque de la machine de fabrication ne doit être nécessaire ensuite.
(cd ffmpeg-8.1.4 \
  && { ./configure --prefix="$work/ff" --disable-autodetect --disable-doc --disable-debug --disable-ffplay --disable-x86asm \
       --enable-zlib --enable-securetransport --enable-libmp3lame \
       --extra-cflags="-I$work/lame/include" --extra-ldflags="-L$work/lame/lib" > configure.log 2>&1 || { tail -30 configure.log ffbuild/config.log; exit 1; }; } \
  && make -j"$jobs" ffmpeg ffprobe > make.log 2>&1 || { tail -40 make.log; exit 1; })
cp ffmpeg-8.1.4/ffmpeg ffmpeg-8.1.4/ffprobe "$out/"
cp ffmpeg-8.1.4/COPYING.LGPLv2.1 "$out/FFMPEG-LICENSE.txt"

(cd quickjs-0.19.0 && cmake -B b -DCMAKE_BUILD_TYPE=Release >/dev/null && cmake --build b --target qjs_exe -j"$jobs" >/dev/null)
cp quickjs-0.19.0/b/qjs "$out/"
cp quickjs-0.19.0/LICENSE "$out/QUICKJS-LICENSE.txt"
strip "$out/ffmpeg" "$out/ffprobe" "$out/qjs"
ls -lh "$out"
