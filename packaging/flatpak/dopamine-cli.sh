#!/bin/sh
set -eu

export DOPAMINE_ROOT="/app/share/dopaminebh"
export DOPAMINE_DATA_DIR="${DOPAMINE_DATA_DIR:-${XDG_DATA_HOME:-$HOME/.local/share}/DopamineBH}"
mkdir -p "$DOPAMINE_DATA_DIR"

export PKG_CONFIG_PATH="/app/lib/pkgconfig:/app/share/pkgconfig${PKG_CONFIG_PATH:+:$PKG_CONFIG_PATH}"
export CPATH="/app/include${CPATH:+:$CPATH}"
export LIBRARY_PATH="/app/lib${LIBRARY_PATH:+:$LIBRARY_PATH}"

exec python3 -u /app/share/dopaminebh/dopamine.py "$@"
