#!/bin/sh
# ステータス行の入力（rate_limits など・Claude Code が数秒ごとに渡す）を開発パネル用に写してから、元のステータス行へ渡す。
# 元のコマンドは同じ設定の置き場の dev-panel-statusline.orig に控える（なければ何も出さない）。
payload=$(cat)
dir="$HOME/.claude/strategy/dev-panel/live"
key=$(printf '%s' "${CLAUDE_CONFIG_DIR:-$HOME/.claude}" | shasum | cut -c1-12)
mkdir -p "$dir" 2>/dev/null
case "$payload" in *'"rate_limits"'*)
  printf '{"at":%s,"cfg":"%s","payload":%s}\n' "$(date +%s)" "${CLAUDE_CONFIG_DIR:-$HOME/.claude}" "$payload" > "$dir/$key.json.tmp" 2>/dev/null \
    && mv "$dir/$key.json.tmp" "$dir/$key.json" ;;
esac
orig="${CLAUDE_CONFIG_DIR:-$HOME/.claude}/dev-panel-statusline.orig"
[ -r "$orig" ] && printf '%s' "$payload" | sh -c "$(cat "$orig")"
exit 0
