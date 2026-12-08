#!/usr/bin/env bash
set -eo pipefail
SEGO_AXIL_BUNDLE="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
source "$HOME/SEGO-Linux/AMD/Vivado/2024.2/settings64.sh"
source "$HOME/SEGO-Linux/AMD/Vitis/2024.2/settings64.sh"
set -u
export OMP_NUM_THREADS=2
export TF_NUM_INTRAOP_THREADS=2
export TF_NUM_INTEROP_THREADS=2
exec "$HOME/SEGO-Linux/envs/qkeras-classic/bin/python" \
    "$SEGO_AXIL_BUNDLE/rebuild_axilite.py" --jupyter "$@"
