#!/usr/bin/env bash
set -e

cd "$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"

if ! command -v python3 >/dev/null 2>&1; then
  echo "Python 3.9+ is required."
  exit 1
fi

python3 - <<'PY'
import sys
raise SystemExit(0 if sys.version_info >= (3, 9) else 1)
PY

if [[ ! -x ".venv/bin/python" ]]; then
  echo "Creating the private Python environment..."
  python3 -m venv .venv
fi

.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -U "yt-dlp[default]"

if ! command -v ffmpeg >/dev/null 2>&1; then
  echo "FFmpeg was not found."
  if command -v apt-get >/dev/null 2>&1; then
    echo "Installing FFmpeg with apt (administrator confirmation may be required)..."
    sudo apt-get update
    sudo apt-get install -y ffmpeg
  elif command -v dnf >/dev/null 2>&1; then
    sudo dnf install -y ffmpeg
  elif command -v pacman >/dev/null 2>&1; then
    sudo pacman -S --needed ffmpeg
  elif command -v brew >/dev/null 2>&1; then
    brew install ffmpeg
  else
    echo "Please install FFmpeg with your system package manager, then run this script again."
  fi
fi

if ! command -v ffmpeg >/dev/null 2>&1; then
  echo "Setup could not find FFmpeg. Install it and run setup-linux.sh again."
  exit 1
fi

echo "Starting Needle / Audio. Keep this terminal open."
.venv/bin/python app.py
