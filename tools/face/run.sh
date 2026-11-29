#!/usr/bin/env bash
# Run the face scripts with the project-owned CUDA 11.8 Python environment.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
PYTHON="$ROOT/runtime/musetalk-env/bin/python"
if [[ ! -x "$PYTHON" ]]; then
    printf '%s\n' "Install the GPU environment at $PYTHON before calibration." >&2
    exit 1
fi
TORCH_LIB="$("$PYTHON" -c 'from importlib.util import find_spec; from pathlib import Path; print(Path(find_spec("torch").origin).parent / "lib")')"
shopt -s nullglob
CUDA_LIB="$ROOT/runtime/face-cuda-libs"
mkdir -p "$CUDA_LIB"
# PyTorch's wheel gives NVRTC a hashed filename; cuDNN dlopens libnvrtc.so.
for library in "$TORCH_LIB"/libnvrtc-*.so.*; do
    [[ "$library" == *builtins* ]] && continue
    ln -sfn "$library" "$CUDA_LIB/libnvrtc.so"
done
export LD_LIBRARY_PATH="$CUDA_LIB:$TORCH_LIB${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export FACE_REQUIRE_CUDA="${FACE_REQUIRE_CUDA:-1}"
exec "$PYTHON" "$@"
