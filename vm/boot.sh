#!/bin/bash
set -eu
cd "$(dirname "$0")/.."
fw="${QEMU_FW:-/Applications/UTM.app/Contents/Resources/qemu}"
test -r "$fw/edk2-i386-vars.fd"
mkdir -p .build/vm
vars=$(mktemp "$PWD/.build/vm/nvram.XXXXXX")
trap 'rm -f "$vars"' EXIT
qemu-img convert -O raw "$fw/edk2-i386-vars.fd" "$vars"
qemu-system-x86_64 -name 'RattleOS Core' -machine q35 -cpu max -m 512 -smp 1 -nic none -no-reboot \
  -drive if=pflash,format=raw,readonly=on,file="$fw/edk2-x86_64-code.fd" \
  -drive if=pflash,format=raw,file="$vars" \
  -drive if=ide,format=raw,file=dist/RattleOS.img,snapshot=on \
  -device VGA,xres=1024,yres=768 -nodefaults -debugcon "file:${RATTLE_BOOT_LOG:-.build/vm/boot.log}" "$@"
