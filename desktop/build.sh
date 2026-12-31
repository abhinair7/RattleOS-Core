#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
done="$PWD/dist/RattleOS.app"
# Built beside the old one and swapped in whole, so that an app that is open now isn't disturbed.
app="$PWD/dist/.RattleOS.app.$$"
trap 'rm -rf "$app"' EXIT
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
<key>NSHighResolutionCapable</key><true/>
<key>NSMicrophoneUsageDescription</key><string>So that you can speak to Rattle OS. This Mac turns your words into text, and no sound leaves it.</string>
<key>NSSpeechRecognitionUsageDescription</key><string>So that you can speak to Rattle OS. This Mac turns your words into text, and no sound leaves it.</string>
</dict></plist>
PLIST
codesign --force --sign - "$app"
rm -rf "$done"
mv "$app" "$done"
