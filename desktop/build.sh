#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
app="$PWD/dist/RattleOS.app"
mkdir -p "$app/Contents/MacOS"
if command -v rustc >/dev/null; then
  compiler=rustc
else
  export RUSTUP_HOME="$PWD/.tools/rustup"
  compiler="$PWD/.tools/cargo/bin/rustc"
fi
"$compiler" --edition=2021 -O desktop/mesh.rs -o "$app/Contents/MacOS/mesh"
codesign --force --sign - "$app/Contents/MacOS/mesh"
swiftc -parse-as-library -module-cache-path .build/swift-cache desktop/Shell.swift desktop/Company.swift desktop/Studio.swift desktop/Product.swift desktop/Viewport.swift desktop/Replay.swift -o "$app/Contents/MacOS/RattleOS"
cat > "$app/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<plist version="1.0"><dict>
<key>CFBundleIdentifier</key><string>dev.rattleos.shell</string>
<key>CFBundleExecutable</key><string>RattleOS</string>
<key>CFBundleName</key><string>RattleOS</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleShortVersionString</key><string>0.1</string>
<key>CFBundleVersion</key><string>1</string>
</dict></plist>
PLIST
codesign --force --sign - "$app"
