# ---- modules/claude-config.sh ----
# クラウドでは手元の ~/.claude/CLAUDE.md が読まれないため、claude/CLAUDE.md をユーザー規約として置く。
# 環境の CLAUDE_SKILLS (claude/skills/ からのパス) をユーザーのスキル ~/.claude/skills/ に置く。
# Claude Code は root で動くので /root/.claude/ になる
module_claude_config() {
  local f
  mkdir -p "$HOME/.claude" &&
  curl -fsSL --retry 3 -o "$HOME/.claude/CLAUDE.md" "$RAW_BASE/claude/CLAUDE.md" || return 1
  for f in ${CLAUDE_SKILLS:-}; do
    curl -fsSL --retry 3 --create-dirs -o "$HOME/.claude/skills/$f" "$RAW_BASE/claude/skills/$f" || return 1
  done
}

check_claude_config() {
  local f
  if [ -s "$HOME/.claude/CLAUDE.md" ]; then check_ok "ユーザー規約 ~/.claude/CLAUDE.md"; else check_ng "ユーザー規約 ~/.claude/CLAUDE.md が無い"; fi
  for f in ${CLAUDE_SKILLS:-}; do
    [ -s "$HOME/.claude/skills/$f" ] || check_ng "スキルのファイル ~/.claude/skills/$f が無い"
  done
}
