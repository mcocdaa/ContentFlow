#!/usr/bin/env bash
set -euo pipefail

# Flock-guarded cron wrapper for ContentFlow daily post-publish operations (Zero-PII).
umask 077

REPO_ROOT="${CONTENTFLOW_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
LOCK_FILE="${CONTENTFLOW_DAILY_OPS_LOCK:-/tmp/contentflow_daily_ops.lock}"
LOG_FILE="${CONTENTFLOW_DAILY_OPS_LOG:-${HOME}/.contentflow/logs/daily_ops.log}"
SAVE_PATH="${CONTENTFLOW_DAILY_OPS_SAVE:-${HOME}/.contentflow/accounts/analytics/daily_ops_latest.md}"
PYTHON_BIN="${CONTENTFLOW_PYTHON:-${REPO_ROOT}/.venv/bin/python}"
MAX_LOG_BYTES="${CONTENTFLOW_DAILY_OPS_LOG_MAX_BYTES:-1048576}"
LOG_BACKUPS="${CONTENTFLOW_DAILY_OPS_LOG_BACKUPS:-5}"

PROXY_URL="${BILIBILI_PROXY:-http://127.0.0.1:7890}"
case "${PROXY_URL,,}" in
  "" | none | off | false)
    unset HTTP_PROXY HTTPS_PROXY http_proxy https_proxy ALL_PROXY all_proxy
    ;;
  *)
    export HTTP_PROXY="${PROXY_URL}"
    export HTTPS_PROXY="${PROXY_URL}"
    export http_proxy="${PROXY_URL}"
    export https_proxy="${PROXY_URL}"
    ;;
esac

mkdir -p "$(dirname "${LOG_FILE}")" "$(dirname "${SAVE_PATH}")"

exec 9>"${LOCK_FILE}"
if ! flock -n 9; then
  printf '[%s] SKIP: daily-ops lock busy (%s)\n' "$(date -Is)" "${LOCK_FILE}" >>"${LOG_FILE}"
  exit 0
fi

rotate_log() {
  if [[ ! -f "${LOG_FILE}" ]]; then
    return 0
  fi
  local size
  size=$(wc -c <"${LOG_FILE}" 2>/dev/null || echo 0)
  if (( size < MAX_LOG_BYTES )); then
    return 0
  fi
  local i
  for (( i = LOG_BACKUPS; i >= 1; i-- )); do
    if [[ -f "${LOG_FILE}.${i}" ]]; then
      if (( i == LOG_BACKUPS )); then
        rm -f "${LOG_FILE}.${i}"
      else
        mv -f "${LOG_FILE}.${i}" "${LOG_FILE}.$((i + 1))"
      fi
    fi
  done
  mv -f "${LOG_FILE}" "${LOG_FILE}.1"
}

rotate_log

{
  printf '[%s] START: daily-ops (save=%s)\n' "$(date -Is)" "${SAVE_PATH}"
  cd "${REPO_ROOT}"
  if "${PYTHON_BIN}" cli.py daily-ops --apply --save "${SAVE_PATH}" "$@"; then
    rc=0
  else
    rc=$?
  fi
  printf '[%s] END: daily-ops (exit=%d)\n' "$(date -Is)" "${rc}"
  exit "${rc}"
} >>"${LOG_FILE}" 2>&1
