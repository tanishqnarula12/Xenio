#!/bin/sh
# Install XENIO Code: the `xenio` command (terminal) and the editor extension (VS Code, Cursor, Antigravity, Windsurf).
#
#   From a copy of this repository:   ./install.sh
#   Or in one line:                   curl -fsSL https://raw.githubusercontent.com/tanishqnarula12/Xenio/main/install.sh | sh
#
# Options: --no-editor (only the command) · --upgrade (pull the newest code first) · --uninstall
# XENIO_HOME: where the one-line install keeps XENIO (default ~/.local/share/xenio-app).
#
# What it changes, and nothing else: XENIO's own folder (.venv inside it), the link ~/.local/bin/xenio, and the extension
# in the editors it finds. It never edits your shell profile: it tells you the line to add if ~/.local/bin is not on PATH.
set -eu

REPO_URL="https://github.com/tanishqnarula12/Xenio.git"
RELEASE_VSIX="https://github.com/tanishqnarula12/Xenio/releases/latest/download/xenio-code.vsix"
BIN_DIR="$HOME/.local/bin"

say() { printf '  %s\n' "$*"; }
step() { printf '\n\033[1;35m▸\033[0m %s\n' "$*"; }
fail() { printf '\n\033[31mxenio install: %s\033[0m\n' "$*" >&2; exit 1; }

find_python() {
  for p in python3.14 python3.13 python3.12 python3.11 python3; do
    if command -v "$p" >/dev/null 2>&1 && "$p" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null; then
      command -v "$p"; return 0
    fi
  done
  return 1
}

editor_clis() {  # every editor CLI found: on PATH, or inside the app bundle
  for c in code cursor antigravity-ide windsurf; do command -v "$c" 2>/dev/null || true; done
  for c in "/Applications/Visual Studio Code.app/Contents/Resources/app/bin/code" \
           "/Applications/Cursor.app/Contents/Resources/app/bin/cursor" \
           "/Applications/Antigravity IDE.app/Contents/Resources/app/bin/antigravity-ide" \
           "/Applications/Windsurf.app/Contents/Resources/app/bin/windsurf"; do
    [ -x "$c" ] && echo "$c"
  done
  return 0
}

unique_clis() {  # the same editor reached two ways (a PATH link and its app bundle) counts once
  editor_clis | while IFS= read -r c; do readlink -f "$c" 2>/dev/null || echo "$c"; done | sort -u
}

main() {
  EDITOR_TOO=1; UPGRADE=0; UNINSTALL=0
  for a in "$@"; do
    case "$a" in
      --no-editor) EDITOR_TOO=0 ;;
      --upgrade) UPGRADE=1 ;;
      --uninstall) UNINSTALL=1 ;;
      -h|--help) sed -n '2,12p' "$0" 2>/dev/null || true; exit 0 ;;
      *) fail "unknown option $a" ;;
    esac
  done

  if [ "$UNINSTALL" = 1 ]; then
    step "Removing XENIO Code"
    if [ -L "$BIN_DIR/xenio" ]; then rm "$BIN_DIR/xenio"; say "removed $BIN_DIR/xenio"; fi
    unique_clis | while IFS= read -r cli; do
      "$cli" --uninstall-extension xenio.xenio-code >/dev/null 2>&1 && say "removed the extension from $(basename "$cli")" || true
    done
    say "XENIO's own folder and your sessions are kept."
    exit 0
  fi

  # 1. XENIO's folder: this copy, or a fresh clone
  HERE=""
  case "$0" in */install.sh|install.sh) HERE="$(cd "$(dirname "$0")" && pwd)" ;; esac
  if [ -n "$HERE" ] && [ -f "$HERE/app/code/cli.py" ]; then
    ROOT="$HERE"
  else
    ROOT="${XENIO_HOME:-$HOME/.local/share/xenio-app}"
    command -v git >/dev/null 2>&1 || fail "git is needed (xcode-select --install)"
    if [ -d "$ROOT/.git" ]; then
      UPGRADE=1
    else
      step "Downloading XENIO into $ROOT"
      git clone --depth 1 "$REPO_URL" "$ROOT"
    fi
  fi
  if [ "$UPGRADE" = 1 ] && [ -d "$ROOT/.git" ]; then
    step "Updating XENIO"
    if [ -n "$(git -C "$ROOT" status --porcelain --untracked-files=no)" ]; then
      say "you have local changes in $ROOT: not updating (commit or stash them first)"
    else
      git -C "$ROOT" pull --ff-only --quiet && say "up to date: $(git -C "$ROOT" log -1 --format='%h %s')"
    fi
  fi

  # 2. Python
  step "Python"
  PY="$(find_python)" || fail "Python 3.11 or newer is needed (brew install python@3.12, or python.org)"
  if [ ! -x "$ROOT/.venv/bin/python" ]; then
    say "making XENIO's environment with $("$PY" --version 2>&1)"
    "$PY" -m venv "$ROOT/.venv"
  fi
  say "installing XENIO's packages (a minute the first time)"
  "$ROOT/.venv/bin/python" -m pip install --quiet --upgrade pip >/dev/null 2>&1 || true
  "$ROOT/.venv/bin/python" -m pip install --quiet -r "$ROOT/requirements.lock" || fail "the packages did not install (see above)"

  # 3. The command
  step "The xenio command"
  mkdir -p "$BIN_DIR"
  if [ -e "$BIN_DIR/xenio" ] && [ ! -L "$BIN_DIR/xenio" ]; then
    fail "$BIN_DIR/xenio exists and is not a link: move it away, then run this again"
  fi
  chmod +x "$ROOT/bin/xenio" 2>/dev/null || true  # a checkout made where file modes are ignored loses the bit
  ln -sfn "$ROOT/bin/xenio" "$BIN_DIR/xenio"
  say "$BIN_DIR/xenio → $ROOT/bin/xenio"
  VERSION="$("$BIN_DIR/xenio" code --version 2>/dev/null)" || fail "xenio code did not start: run $BIN_DIR/xenio code --version to see why"
  say "$VERSION"
  case ":$PATH:" in
    *":$BIN_DIR:"*) ;;
    *) say "add this line to ~/.zshrc so 'xenio' works everywhere:"
       say "  export PATH=\"\$HOME/.local/bin:\$PATH\"" ;;
  esac

  # 4. The editor extension
  if [ "$EDITOR_TOO" = 1 ]; then
    step "The editor extension"
    CLIS="$(unique_clis)"
    if [ -z "$CLIS" ]; then
      say "no VS Code, Cursor, Antigravity or Windsurf found: skipped (run this again after installing one)"
    else
      VSIX="$ROOT/vscode/xenio-code.vsix"
      if [ ! -f "$VSIX" ]; then
        TMP_VSIX="$(mktemp -d)/xenio-code.vsix"
        if curl -fsSL "$RELEASE_VSIX" -o "$TMP_VSIX" 2>/dev/null; then
          VSIX="$TMP_VSIX"; say "downloaded the extension from XENIO's latest release"
        elif command -v npm >/dev/null 2>&1; then
          say "building the extension (npm)"
          (cd "$ROOT/vscode" && npm ci --silent && npm run --silent package >/dev/null) || fail "the extension did not build"
        else
          fail "the extension could not be downloaded, and npm is not here to build it (or use --no-editor)"
        fi
      fi
      echo "$CLIS" | while IFS= read -r cli; do
        if "$cli" --install-extension "$VSIX" --force >/dev/null 2>&1; then say "installed in $(basename "$cli")"
        else say "could not install in $(basename "$cli")"; fi
      done
      say "reload the editor window, then open XENIO Code from the X in the sidebar"
    fi
  fi

  step "Done"
  say "Terminal:  cd into a project, then: xenio code"
  say "Editor:    the X in the sidebar"
  say "Uninstall: $ROOT/install.sh --uninstall"
}

main "$@"
