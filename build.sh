#!/bin/bash
# Builds dist/DEUS.app and dist/DEUS-mac.dmg on a Mac with Apple silicon. Usage: ./build.sh [--skip-tests]
set -euo pipefail
cd "$(dirname "$0")"

[ -d venv ] || python3.12 -m venv venv
python=venv/bin/python
$python -m pip install --disable-pip-version-check -q -r requirements-dev.txt
$python scripts/make_icon.py
$python scripts/make_terms.py
[ "${1:-}" = "--skip-tests" ] || $python -m pytest -q
$python -m PyInstaller --noconfirm --clean --log-level WARN deus.spec
codesign --verify --deep --strict dist/DEUS.app

image=build/dmg
rm -rf "$image" dist/DEUS-mac.dmg
mkdir -p "$image"
ditto dist/DEUS.app "$image/DEUS.app"
ln -s /Applications "$image/Applications"
# hdiutil sometimes finds the folder busy right after it was written.
for attempt in 1 2 3; do
  hdiutil create -quiet -volname DEUS -srcfolder "$image" -format UDZO -ov dist/DEUS-mac.dmg && break
  [ "$attempt" = 3 ] && exit 1
  sleep 5
done
ls -lh dist/DEUS-mac.dmg
