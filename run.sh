#!/bin/sh
# No arguments: the desktop app. With arguments: the command line, e.g. ./run.sh <DCS URL>
D="$(cd "$(dirname "$0")" && pwd)"
export PYTHONPATH="$D"
# Homebrew's libraries are not on the default search path that WeasyPrint uses.
if [ "$(uname -s)" = Darwin ]; then
  export DYLD_FALLBACK_LIBRARY_PATH="$(brew --prefix)/lib${DYLD_FALLBACK_LIBRARY_PATH:+:$DYLD_FALLBACK_LIBRARY_PATH}"
fi
if [ $# -eq 0 ]; then
  exec "$D/.venv/bin/python" -m gui.app
else
  exec "$D/.venv/bin/python" -m service_notation_generator "$@"
fi
