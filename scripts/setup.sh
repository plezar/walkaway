#!/bin/sh
# Run from the installed plugin, from any directory.
set -eu
fail() { printf '%s\n' "Walkaway setup: $*" >&2; exit 1; }
case "$#:${1-}" in
  0:|1:--repair) ;;
  *) fail 'usage: setup.sh [--repair]' ;;
esac
[ "$(uname -s)" = Darwin ] || fail 'requires macOS with a logged-in graphical session.'
command -v uv >/dev/null 2>&1 || fail 'install uv: https://docs.astral.sh/uv/getting-started/installation/ then retry.'
if [ -z "${CLAUDECODE:-}" ]; then
  command -v codex >/dev/null 2>&1 || fail 'install and authenticate Codex CLI: https://developers.openai.com/codex/cli/ then retry.'
fi
python=$(uv python find --no-project '>=3.12') || fail 'Python 3.12+ is required; run uv python install 3.12, then retry.'
plugin=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
manifest="$plugin/.codex-plugin/runtime.json"
source=$("$python" -I -c 'import json, sys; print(json.load(open(sys.argv[1]))["source"])' "$manifest")
bin_dir=$(uv tool dir --bin)
case "$PATH" in
  "$bin_dir"|"$bin_dir":*) ;;
  *) export PATH="$bin_dir:$PATH" ;;
esac

align() {
  if [ "$("$bin_dir/walkaway" --version 2>/dev/null || true)" = "walkaway ${source##*@v}" ]; then
    "$bin_dir/walkaway" setup --deployment "$manifest" --bin-dir "$bin_dir" "$@"
  else
    # Bootstrap setup when the public runtime predates it. The temporary
    # interpreter is never registered as the monitor.
    uv --no-config tool run --isolated --python '>=3.12' --from "$source" \
      walkaway setup --deployment "$manifest" --bin-dir "$bin_dir" "$@"
  fi
}
result=$(align "$@") ||
  fail 'alignment failed; inspect the diagnostic above and retry setup after correcting it.'
printf '%s\n' "$result"
status=$(printf '%s\n' "$result" | "$python" -I -c 'import json, sys; print(json.load(sys.stdin)["status"])')
if [ "$status" != deferred ]; then
  uv tool update-shell
  printf '\nUse this PATH in the current agent shell:\nexport PATH="%s:$PATH"\n' "$bin_dir"
fi
