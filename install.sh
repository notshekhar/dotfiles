#!/bin/bash
# Bootstrap these dotfiles on a fresh Mac.
# Safe to re-run: existing real configs are backed up to *.bak once,
# existing correct symlinks are left alone.
set -euo pipefail

DOTFILES="$(cd "$(dirname "$0")" && pwd)"

link() {
  local src="$1" dst="$2"
  if [ -L "$dst" ] && [ "$(readlink "$dst")" = "$src" ]; then
    echo "ok      $dst"
    return
  fi
  if [ -e "$dst" ]; then
    echo "backup  $dst -> $dst.bak"
    rm -rf "$dst.bak"
    mv "$dst" "$dst.bak"
  fi
  mkdir -p "$(dirname "$dst")"
  ln -s "$src" "$dst"
  echo "link    $dst -> $src"
}

# Point Claude Code's statusLine at the shared script, keeping every other
# setting. Leaves an existing statusLine alone so a custom one isn't clobbered.
enable_claude_statusline() {
  python3 - "$HOME/.claude/settings.json" <<'EOF'
import json, os, sys
path = sys.argv[1]
settings = json.load(open(path)) if os.path.exists(path) else {}
if "statusLine" in settings:
    print(f"ok      {path} already has a statusLine")
    sys.exit()
settings["statusLine"] = {"type": "command", "command": "python3 $HOME/.claude/scripts/status.py"}
os.makedirs(os.path.dirname(path), exist_ok=True)
with open(path, "w") as f:
    json.dump(settings, f, indent=2)
    f.write("\n")
print(f"set     {path} statusLine")
EOF
}

# --- Homebrew ---------------------------------------------------------------
if ! command -v brew >/dev/null; then
  echo "Installing Homebrew..."
  /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
  eval "$(/opt/homebrew/bin/brew shellenv)"
fi
brew bundle --file="$DOTFILES/Brewfile"

# --- oh-my-zsh (required by zshrc) -------------------------------------------
if [ ! -d "$HOME/.oh-my-zsh" ]; then
  echo "Installing oh-my-zsh..."
  RUNZSH=no KEEP_ZSHRC=yes sh -c \
    "$(curl -fsSL https://raw.githubusercontent.com/ohmyzsh/ohmyzsh/master/tools/install.sh)"
fi

# --- npm globals (tree-sitter CLI for nvim, mermaid for markdown preview) ----
npm ls -g tree-sitter-cli >/dev/null 2>&1 || npm install -g tree-sitter-cli
npm ls -g @mermaid-js/mermaid-cli >/dev/null 2>&1 || npm install -g @mermaid-js/mermaid-cli

# --- symlinks -----------------------------------------------------------------
link "$DOTFILES/nvim" "$HOME/.config/nvim"
link "$DOTFILES/ghostty/config" "$HOME/.config/ghostty/config"
link "$DOTFILES/zshrc" "$HOME/.zshrc"
link "$DOTFILES/.tmux.conf" "$HOME/.tmux.conf"
# Zed keeps state (prompts, extensions) next to these, so link files, not the dir.
link "$DOTFILES/zed/settings.json" "$HOME/.config/zed/settings.json"
link "$DOTFILES/zed/keymap.json" "$HOME/.config/zed/keymap.json"
link "$DOTFILES/zed/tasks.json" "$HOME/.config/zed/tasks.json"
# Claude Code keeps auth, history and personal settings in ~/.claude, so only
# the status line script is shared; settings.json just gets pointed at it.
link "$DOTFILES/.claude/scripts/status.py" "$HOME/.claude/scripts/status.py"
enable_claude_statusline

# --- nvim plugins + language servers ------------------------------------------
echo "Installing nvim plugins (takes a minute on first run)..."
nvim --headless "+Lazy! restore" +qa
nvim --headless -c "Lazy load mason.nvim" \
  -c "MasonInstall vtsls zls lua-language-server stylua shfmt json-lsp marksman markdownlint-cli2 markdown-toc prettier tree-sitter-cli" \
  -c "qa" || true

echo
echo "Done. Open a new terminal, run 'vi', enjoy."
