#!/usr/bin/env bash
# Build a menu bar app (no Dock icon) from apps/<dir>/main.swift and start it.
# usage: apps/build.sh usage|fkit      Add the .app to Login Items to keep it.
set -euo pipefail
dir=${1:?usage: apps/build.sh <app folder>}
cd "$(dirname "$0")/$dir"; here=$(pwd -P)
name=$(sed -n 's/^\/\/ app: //p' main.swift); name=${name:?main.swift needs a "// app: Name" line}
app="$here/$name.app/Contents"; mkdir -p "$app/MacOS"
swiftc -O ../menubar.swift main.swift -o "$app/MacOS/$name"
cat > "$app/Info.plist" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleName</key><string>$name</string>
<key>CFBundleIdentifier</key><string>local.fkit.$dir</string>
<key>CFBundleExecutable</key><string>$name</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>LSUIElement</key><true/>
</dict></plist>
PL
pkill -x "$name" 2>/dev/null || true; sleep 0.3
open "$here/$name.app"
echo "output: $here/$name.app"
