#!/bin/sh
# An earlier Walkaway runtime may be installed before Claude setup.
run_hook() {
  if "$1" session-start --help >/dev/null 2>&1; then
    exec "$1" session-start
  fi
}

if command -v walkaway >/dev/null 2>&1; then
  run_hook walkaway
fi
if command -v uv >/dev/null 2>&1; then
  bin_dir=$(uv tool dir --bin 2>/dev/null) || exit 0
  if [ -x "$bin_dir/walkaway" ]; then
    run_hook "$bin_dir/walkaway"
  fi
fi
