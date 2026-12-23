#!/bin/sh
# Linux and macOS installer: system libraries (Pango for WeasyPrint, xcb-cursor for Qt on Linux),
# then a Python virtual environment in .venv with the packages from requirements.txt.
set -eu
cd "$(dirname "$0")"

case "$(uname -s)" in
  Darwin)
    command -v brew >/dev/null || { echo "Install Homebrew first: https://brew.sh"; exit 1; }
    brew install python pango
    PY="$(brew --prefix)/bin/python3"
    ;;
  Linux)
    if command -v apt-get >/dev/null; then
      sudo apt-get install -y python3 python3-venv libpango-1.0-0 libpangoft2-1.0-0 libxcb-cursor0
    elif command -v dnf >/dev/null; then
      sudo dnf install -y python3 pango xcb-util-cursor
    elif command -v pacman >/dev/null; then
      sudo pacman -S --needed --noconfirm python pango xcb-util-cursor
    else
      echo "Unknown package manager: install Python 3.10-3.15 and Pango yourself. Continuing."
    fi
    PY=python3
    ;;
  *)
    echo "Unsupported system $(uname -s). On Windows, run install.ps1."; exit 1
    ;;
esac

"$PY" -c 'import sys; sys.exit(not (3, 10) <= sys.version_info[:2] < (3, 16))' \
  || { echo "Need Python 3.10 to 3.15, found $("$PY" --version)"; exit 1; }
"$PY" -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt
echo "Installed. Start the app with ./run.sh"
