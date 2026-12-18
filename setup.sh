#!/usr/bin/env bash
# Run from a downloaded source checkout. Never source this script or run as root.
set -euo pipefail
task_source_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
exec /usr/bin/python3 -B "$task_source_dir/tools/bootstrap.py" "$@"
