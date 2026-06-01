#!/bin/sh
# Claude Code Stop hook: fires when Claude finishes responding. We touch a
# per-session sentinel file (path provided via env) so the backend has a robust
# "turn finished" signal instead of scraping the terminal stream.
if [ -n "$PERSEVERANCE_SENTINEL" ]; then
  mkdir -p "$(dirname "$PERSEVERANCE_SENTINEL")" 2>/dev/null
  date +%s > "$PERSEVERANCE_SENTINEL" 2>/dev/null
fi
exit 0
