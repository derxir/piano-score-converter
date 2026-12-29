#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
[[ $(uname -sm) == "Darwin arm64" ]] || { echo 'Requires Apple Silicon macOS'; exit 1; }
mkdir -p .build dist
uv venv --allow-existing --managed-python --python 3.11 .build/venv
python=.build/venv/bin/python
uv pip sync --python "$python" mac-arm64.lock
uv pip install --python "$python" nodejs-wheel-binaries==24.19.0 yt-dlp-ejs==0.9.0
export PIANO_CHECKPOINT="$PWD/.build/model.pth"
"$python" -c 'from transcribe import prepare_checkpoint; prepare_checkpoint()'
"$python" test_notation.py
stage=$(mktemp -d "$PWD/.build/staging.XXXXXX")
app="$stage/Piano Pages.app"
contents="$app/Contents"
res="$contents/Resources"
mkdir -p "$res" "$contents/MacOS"
home=$("$python" -c 'import sys;print(sys.base_prefix)')
site=$("$python" -c 'import sysconfig;print(sysconfig.get_path("purelib"))')
cp -R "$home"/ "$res/runtime"
cp -R "$site"/ "$res/runtime/lib/python3.11/site-packages/"
cp "$site/nodejs_wheel/bin/node" "$res/node"
cp "$PIANO_CHECKPOINT.zip.pth" "$res/piano.pth"
cp {sheet,notation,transcribe,audit,vision}.py mac/worker.py LICENSE "$res/"
cp mac/Info.plist "$contents/"
swiftc -O -module-cache-path .build/swift-cache -parse-as-library mac/Piano.swift -o "$contents/MacOS/PianoPages"
codesign --force --sign - "$app"
codesign --verify "$app"
if [[ -e "dist/Piano Pages.app" ]]; then
    mv "dist/Piano Pages.app" "$stage/previous.app"
fi
mv "$app" dist/
echo 'Built dist/Piano Pages.app'
