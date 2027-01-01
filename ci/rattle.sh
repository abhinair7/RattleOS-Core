#!/usr/bin/env bash
# Build the Rattle compiler from source, as far as the time allows. It can be run again: the first stage, which is the long one, goes on
# where it stopped, and a finished stage is not built twice. The steps are the ones of references/rattle/rattle/bootstrap.sh, without its
# clean start and without the rebuilds that only show that the compiler can rebuild itself byte for byte.
set -euo pipefail
cd "$(dirname "$0")/../references/rattle/rattle"
source bootstrap/steps.sh
mkdir -p build/stage{1..3}
export ANTT_CACHE_DIR=$PWD/build/stage1/antt-cache

echo "Stage 0: the proof checker"
build_antt
generate_sources
bootstrap/mounts/generate.sh

if [ ! -e build/stage1.done ]; then
  echo "Stage 1: a first compiler"
  compile_with_antt build/stage1/bootstrap
  touch build/stage1.done
fi
if [ ! -e build/stage2.done ]; then
  echo "Stage 2: the whole compiler"
  compile_with_prover build/stage1/bootstrap build/stage2
  build_image
  link build/stage1/bootstrap build/stage2 rattle --image $image
  touch build/stage2.done
fi
install -D build/stage2/rattle build/rattle
echo "The compiler is build/rattle, and no theorem covers it."
sha256sum build/rattle
