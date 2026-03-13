#!/bin/bash
# cleanup_renders.sh — Remove old render MP4s and job directories
# Cron: 0 3 * * * scripts/cleanup_renders.sh
set -euo pipefail

# ── Clean render MP4s older than 7 days ──────────────────────────────────────
RENDER_DIRS=("${RENDERS_DIR:-/renders}")

for dir in "${RENDER_DIRS[@]}"; do
    if [ -d "$dir" ]; then
        count=$(find "$dir" -name "render-*.mp4" -mtime +7 -type f 2>/dev/null | wc -l)
        if [ "$count" -gt 0 ]; then
            find "$dir" -name "render-*.mp4" -mtime +7 -type f -delete
            echo "[cleanup] Deleted $count render(s) from $dir"
        fi
    fi
done

# ── Clean job directories older than 14 days ─────────────────────────────────
JOBS_DIR="${JOBS_DIR:-public/jobs}"

if [ -d "$JOBS_DIR" ]; then
    count=$(find "$JOBS_DIR" -maxdepth 1 -mindepth 1 -type d -mtime +14 2>/dev/null | wc -l)
    if [ "$count" -gt 0 ]; then
        find "$JOBS_DIR" -maxdepth 1 -mindepth 1 -type d -mtime +14 -exec rm -rf {} +
        echo "[cleanup] Deleted $count job dir(s) from $JOBS_DIR"
    fi
fi

# ── Clean stale topic caches older than 7 days ───────────────────────────────
stale=$(find /tmp -name "phantom-topics-*.json" -mtime +7 -type f 2>/dev/null | wc -l)
if [ "$stale" -gt 0 ]; then
    find /tmp -name "phantom-topics-*.json" -mtime +7 -type f -delete
    echo "[cleanup] Deleted $stale stale topic cache(s)"
fi

# ── Clean old R2 objects (renders + carousel slides) ─────────────────────────
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV="${VENV_PYTHON:-python3}"
CLEANUP_R2="${SCRIPT_DIR}/cleanup_r2.py"

if [ -f "$CLEANUP_R2" ] && [ -x "$VENV" ]; then
    $VENV $CLEANUP_R2 --days 14 2>&1 || echo "[cleanup] R2 cleanup failed (non-fatal)"
fi
