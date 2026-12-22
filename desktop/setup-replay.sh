#!/bin/bash
# Explicit provisioning only. No automatic package or model downloads at runtime.
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
mkdir -p .tools/smol
if [[ ! -x .tools/training/bin/python ]]; then
  uv venv --python 3.12 .tools/training
fi
uv pip install --python .tools/training/bin/python --only-binary=:all: -r desktop/training-requirements.txt
revision=12fd25f77366fa6b3b4b768ec3050bf629380bac
tmp=$(mktemp -d .tools/smol/setup.XXXXXX)
trap 'rm -f "$tmp"/{model.safetensors,tokenizer.json,config.json}; rmdir "$tmp"' EXIT
while read -r sum name; do
  file=".tools/smol/$name"
  if [[ -f "$file" && ! -L "$file" && "$(shasum -a 256 "$file" | cut -d ' ' -f 1)" == "$sum" ]]; then continue; fi
  curl --fail --silent --show-error --location --proto '=https' --proto-redir '=https' --max-time 600 "https://huggingface.co/HuggingFaceTB/SmolLM2-135M-Instruct/resolve/$revision/$name" -o "$tmp/$name"
  printf '%s  %s\n' "$sum" "$tmp/$name" | shasum -a 256 -c -
  mv "$tmp/$name" "$file"
done <<'FILES'
5af571cbf074e6d21a03528d2330792e532ca608f24ac70a143f6b369968ab8c model.safetensors
8eb740e8bbe4cff95ea7b4588d17a2432deb16e8075bc5828ff7ba9be94d982a config.json
9ca9acddb6525a194ec8ac7a87f24fbba7232a9a15ffa1af0c1224fcd888e47c tokenizer.json
FILES
