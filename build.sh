#!/usr/bin/env bash
# Сборка dist/Yukogram.zip для Windows. Нужны: Go 1.24+ и Python 3 (LLVM не нужен — ресурсы делает res/mkres.py).
set -euo pipefail
cd "$(dirname "$0")"
OUT=dist/Yukogram
VERSION=$(python3 -c "import re; print(re.search(r'__version__ *= *.([0-9.]+)', open('app/yukogram/__init__.py', encoding='utf-8').read()).group(1))")
rm -rf dist && mkdir -p "$OUT"
(
  cd launcher
  go test ./...
  python3 res/mkres.py "$VERSION"
  GOOS=windows GOARCH=amd64 go build -trimpath -ldflags "-H windowsgui -s -w" -o "../$OUT/Yukogram.exe" .
  rm -f rsrc_windows_amd64.syso
)
cp -r app "$OUT/app"
cp -r launcher "$OUT/app/launcher"
find "$OUT" -name __pycache__ -prune -exec rm -rf {} +
python3 - <<'PY'
import os, zipfile
text = open("release/README.txt", encoding="utf-8").read().replace("\r\n", "\n").replace("\n", "\r\n")
open("dist/Yukogram/README.txt", "w", encoding="utf-8-sig", newline="").write(text)
with zipfile.ZipFile("dist/Yukogram.zip", "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
    for root, dirs, files in os.walk("dist/Yukogram"):
        dirs.sort()
        for f in sorted(files):
            p = os.path.join(root, f)
            z.write(p, os.path.relpath(p, "dist"))
print("Готово: dist/Yukogram.zip")
PY
