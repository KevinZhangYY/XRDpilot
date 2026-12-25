#!/bin/zsh
set -eu
cd "${0:A:h}"
export MPLCONFIGDIR="$PWD/.local/mpl"
exec .venv/bin/xrdpilot ui
