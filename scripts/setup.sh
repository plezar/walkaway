#!/bin/sh
# Run from the installed plugin. No checkout or source-path injection needed.
set -eu
fail() { printf '%s\n' "Walkaway setup: $*" >&2; exit 1; }
[ "$(uname -s)" = Darwin ] || fail 'requires macOS with a logged-in graphical session.'
command -v uv >/dev/null 2>&1 || fail 'install uv: https://docs.astral.sh/uv/getting-started/installation/ then retry.'
command -v codex >/dev/null 2>&1 || fail 'install and authenticate Codex CLI: https://developers.openai.com/codex/cli/ then retry.'
uv python find '>=3.12' >/dev/null 2>&1 || fail 'Python 3.12+ is required; run uv python install 3.12, then retry.'
# A persistent uv tool environment survives plugin cache refreshes.
uv tool install --python '>=3.12' --from 'git+https://github.com/plezar/walkaway.git@v0.1.0' walkaway
bin_dir=$(uv tool dir --bin)
export PATH="$bin_dir:$PATH"
uv tool update-shell
"$bin_dir/walkaway" setup
printf '\nWalkaway is installed at %s/walkaway. Use this PATH in the current agent shell:\nexport PATH="%s:$PATH"\n' "$bin_dir" "$bin_dir"
