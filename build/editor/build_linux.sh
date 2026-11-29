#!/usr/bin/env bash
# Build the standalone editor (src/top/libs/miniedit) as a Nuitka one-file
# program. Nuitka runs in a throwaway venv so the system Python stays clean.
#   build/editor/build_linux.sh [output-dir]      (default: src/top/libs)
# Needs: python3, python3-venv, python3-tk, gcc, patchelf.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
OUT="${1:-$ROOT/src/top/libs}"
VENV="$(mktemp -d)/nuitka-venv"
trap 'rm -rf "$(dirname "$VENV")"' EXIT
python3 -m venv "$VENV"
# zstandard: without it Nuitka writes the one-file program uncompressed
# (47-68 MB instead of ~16). Pillow: pictures (floor plans) and icons.
# PyOpenGL + pyopengltk: the GPU view (uses the machine's libGL at run time).
"$VENV/bin/pip" install --quiet 'nuitka==4.4' zstandard pillow \
  'PyOpenGL==3.1.10' 'pyopengltk==0.0.4'
cd "$ROOT/src/top/libs"
"$VENV/bin/python" -m nuitka --onefile --assume-yes-for-downloads \
  --enable-plugin=tk-inter --nofollow-import-to=mininet,mn_wifi \
  --include-module=walls --include-module=ui_common --include-module=fsutil \
  --include-module=editor_ui --include-module=routes --include-package=contracts \
  --include-module=ui_kit --include-module=gl_view \
  --include-package=OpenGL --include-package=pyopengltk \
  --output-dir="$(dirname "$VENV")/out" --output-filename=miniedit \
  custom_edit.py
install -m 0755 "$(dirname "$VENV")/out/miniedit" "$OUT/miniedit"
echo "built $OUT/miniedit"
