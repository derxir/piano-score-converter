#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/../dist"
app="Piano Pages.app"
codesign --verify "$app"
version=$(/usr/libexec/PlistBuddy -c 'Print CFBundleShortVersionString' "$app/Contents/Info.plist")
file="Piano-Pages-$version-macOS-arm64.zip"
ditto -c -k --norsrc --keepParent "$app" "$file"
unzip -tq "$file"
shasum -a 256 "$file" > "$file.sha256"
