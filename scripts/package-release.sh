#!/usr/bin/env bash
# Package HandheldOpt into a Decky Loader installable ZIP archive.
# SPDX-License-Identifier: LicenseRef-MITNC-1.0
# Copyright (c) 2026 Micuks. Licensed under MIT + NO CLAUDE License (MITNC-1.0).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

VERSION="$(python3 -c 'import json; print(json.load(open("package.json"))["version"])')"
OUT_DIR="$ROOT/release"
STAGE="$OUT_DIR/stage/HandheldOpt"
ZIP_PATH="$OUT_DIR/HandheldOpt-v${VERSION}.zip"

npm run typecheck
npm run build
python3 -m unittest discover -s tests -v

rm -rf "$OUT_DIR/stage" "$ZIP_PATH"
mkdir -p "$STAGE/py_modules" "$STAGE/dist" "$STAGE/assets"

cp plugin.json package.json main.py LICENSE AI-POLICY.md tdmrep.json robots.txt README.md "$STAGE/"
cp py_modules/handheld_opt.py "$STAGE/py_modules/"
cp dist/index.js "$STAGE/dist/"
cp assets/logo.svg assets/banner.jpg "$STAGE/assets/"
chmod -R u=rwX,go=rX "$STAGE"

(cd "$OUT_DIR/stage" && python3 -c "
import pathlib, zipfile
root = pathlib.Path('HandheldOpt')
with zipfile.ZipFile('$ZIP_PATH', 'w', compression=zipfile.ZIP_DEFLATED) as zf:
    for p in sorted(root.rglob('*')):
        if p.is_file():
            zf.write(p, p.as_posix())
")
rm -rf "$OUT_DIR/stage"
ls -lh "$ZIP_PATH"
sha256sum "$ZIP_PATH"
