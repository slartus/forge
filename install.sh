#!/bin/sh
set -eu
name=forge
setup_path=1
for arg in "$@"; do
    case "$arg" in --no-path) setup_path=0 ;; *) name=$arg ;; esac
done
case "$name" in ''|*[!a-zA-Z0-9_-]*) exit 1;; esac
src=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
python3 "$src/src/version_manager.py" "$name"
if [ "$setup_path" = 1 ]; then
    python3 "$src/src/shell_setup.py" "$name"
fi
printf '%s\n' "Open a new terminal (or restart the IDE) and run: $name"
