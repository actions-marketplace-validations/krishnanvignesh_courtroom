#!/usr/bin/env sh
SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)

if command -v python3 >/dev/null 2>&1; then
  exec python3 "$SCRIPT_DIR/courtroom_hook.py" "$@"
elif command -v python >/dev/null 2>&1; then
  exec python "$SCRIPT_DIR/courtroom_hook.py" "$@"
elif command -v py >/dev/null 2>&1; then
  exec py -3 "$SCRIPT_DIR/courtroom_hook.py" "$@"
fi

echo "Courtroom warning: Python 3 not found on PATH; skipping hook check." >&2
exit 0
