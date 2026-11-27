# dotfiles

My Mac setup: Neovim (LazyVim), Zed, Ghostty, zsh.

## What's inside

| Path | Symlinked to | What |
|---|---|---|
| `nvim/` | `~/.config/nvim` | LazyVim: LSP (TypeScript, Zig, Lua, JSON, Markdown), Cursor Dark theme, git signs + lazygit, spell check + dictionary word completion, instant which-key, format-on-save off |
| `ghostty/config` | `~/.config/ghostty/config` | Ghostty terminal config |
| `zed/settings.json`, `zed/keymap.json` | `~/.config/zed/` | Zed set up to feel like Cursor: Cursor keymap + multi-cursor, peek-style definition/references popup, Cursor Dark colours, Material icons, alt-q formats with Prettier |
| `zshrc` | `~/.zshrc` | oh-my-zsh, autosuggestions, syntax highlighting, fzf, zoxide, `vi`/`vim` → nvim, prompt timer |
| `.tmux.conf` | `~/.tmux.conf` | tmux config |
| `.claude/scripts/status.py` | `~/.claude/scripts/status.py` | Claude Code status line: model + effort, folder, branch, session + today cost, context bar, session tokens, session time, mood. Clean `petal` style by default; `python3 status.py --style cute\|petal` or `--color pink\|blossom\|sakura` to switch |
| `Brewfile` | — | every brew/cask dependency |
| `install.sh` | — | one-command bootstrap |

## Setup on a new Mac

```sh
git clone https://github.com/notshekhar/dotfiles.git ~/dotfiles
~/dotfiles/install.sh
```

The script installs Homebrew (if missing), all Brewfile deps, oh-my-zsh,
npm globals, symlinks the configs (backing up anything already there to
`*.bak`), and pre-installs all nvim plugins + language servers pinned by
`nvim/lazy-lock.json`. Re-running it is safe.

## Keeping laptops in sync

Configs are symlinks into this repo, so edits are immediately "in" the repo:

```sh
cd ~/dotfiles
git add -A && git commit -m "update" && git push   # laptop A
git pull && nvim --headless "+Lazy! restore" +qa   # laptop B
```

## Just the Claude Code status line

```sh
mkdir -p ~/.claude/scripts
curl -fsSL https://raw.githubusercontent.com/notshekhar/dotfiles/main/.claude/scripts/status.py \
  -o ~/.claude/scripts/status.py
```

Then add this to `~/.claude/settings.json`:

```json
"statusLine": { "type": "command", "command": "python3 $HOME/.claude/scripts/status.py" }
```

Needs only `python3` and a terminal with true colour.
