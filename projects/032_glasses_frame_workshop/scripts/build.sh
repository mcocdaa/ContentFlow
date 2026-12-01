#!/usr/bin/env bash
set -euo pipefail
proj_dir="$(cd "$(dirname "$0")/.." && pwd)"
cd "$proj_dir/../.."
check_memory() {
  free -m
  if ! free -m | awk '/^Mem:/{exit !($7 >= 5000)}' ; then
    echo 'Available memory below 5000 MiB' >&2
    exit 1
  fi
}
stage() {
  check_memory
  case "$1" in
    voice) .venv/bin/python -m scripts.narrate_motion_cards "$proj_dir" 180 ;;
    picture) PYTHONPATH=. .venv/bin/python "$proj_dir/scripts/picture.py" ;;
    assemble) .venv/bin/python cli.py assemble-episode --spec "$proj_dir/episode_spec.json" ;;
    quality) .venv/bin/python cli.py quality-check --project "$proj_dir" --threshold 90 --output-json "$proj_dir/output/quality_check.json" ;;
    *) echo 'usage: build.sh [voice|picture|assemble|quality]' >&2; exit 2 ;;
  esac
}
if (( $# )); then stage "$1"; else stage voice; stage picture; stage assemble; fi
