#!/bin/bash
set -eu
cd "$(dirname "$0")"
if ! /usr/bin/env python3 -c 'import tkinter, docx, lxml'; then
  echo '请先按 README 安装 Python 依赖。'
  exit 1
fi
exec /usr/bin/env python3 app.py
