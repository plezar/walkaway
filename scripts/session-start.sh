#!/bin/sh
# Before setup there is no installed runtime, so leave the session alone.
if command -v walkaway >/dev/null 2>&1; then
  exec walkaway session-start
fi
if command -v uv >/dev/null 2>&1; then
  bin_dir=$(uv tool dir --bin 2>/dev/null) || exit 0
  if [ -x "$bin_dir/walkaway" ]; then
    exec "$bin_dir/walkaway" session-start
  fi
fi
