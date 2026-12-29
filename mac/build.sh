#!/bin/bash
set -eu
cd "$(dirname "$0")"
app="$PWD/../../../outputs/Piano Pages.app"
contents="$app/Contents"
res="$contents/Resources"
mkdir -p "$res" "$contents/MacOS"
if [ ! -e "$res/runtime/bin/python3" ]; then
    home=$(sed -n 's/^home = //p' ../../.venv/pyvenv.cfg)
    cp -R "$home/.."/ "$res/runtime"
    cp -R ../../.venv/lib/python3.11/site-packages/ "$res/runtime/lib/python3.11/site-packages/"
    cp ../../model.pth.zip.pth "$res/piano.pth"
fi
cp ../{sheet,notation,transcribe,audit,vision}.py worker.py "$res/"
cp ../../youtube/nodejs_wheel/bin/node "$res/node"
cp -R ../../youtube/yt_dlp_ejs* "$res/runtime/lib/python3.11/site-packages/"
cp Info.plist "$contents/"
swiftc -module-cache-path ../../swift-cache -parse-as-library Piano.swift -o "$contents/MacOS/PianoPages"
codesign --force --sign - "$app"
