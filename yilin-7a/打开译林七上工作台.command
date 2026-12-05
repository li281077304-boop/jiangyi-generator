#!/bin/bash
set -eu
cd "$(dirname "$0")"
if /usr/bin/curl -fsS http://127.0.0.1:5138/api/health 2>/dev/null | /usr/bin/grep -q 'yilin-unit1'; then
  exec /usr/bin/open http://127.0.0.1:5138/
fi
python="../.yilin-env/bin/python"
if [ ! -x "$python" ]; then
  echo "请先按 README 安装工作台环境。"
  exit 1
fi
exec "$python" workbench.py --output "${YILIN_WORKBENCH_OUTPUT:-$HOME/Downloads/译林七上工作台成品}" --open
