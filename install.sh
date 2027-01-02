#!/bin/sh
# Install XENIO with one line:
#
#   curl -fsSL https://raw.githubusercontent.com/tanishqnarula12/Xenio/main/install.sh | sh
#
# It asks one question (which free key to use), and ends with XENIO open and talking. Safe to run again: it goes on where it stopped.
# From a copy of this repository: ./install.sh
#
# For a Mac (Apple silicon) and for Linux; Windows has install.ps1.
#
# It brings XENIO's core: the voice, the chat, its hands on your computer, and its app. The phone app, the server and the editor extension are extras
# for later (docs/), and nothing here waits for them.
#
# Options: --no-questions  ask nothing (add the key later with `xenio setup`)
#          --code-only     only XENIO Code instead: the `xenio` command and the extension for VS Code, Cursor, Antigravity and Windsurf
#                          (--no-editor: without the extension)
#          --upgrade       pull the newest XENIO first       --uninstall   take it off this computer again
# XENIO_HOME: where the one-line install keeps XENIO (default ~/.local/share/xenio-app).
#
# What it changes, and nothing else: XENIO's own folder (its Python, tools and packages stay inside it), the link ~/.local/bin/xenio, XENIO in
# ~/Applications (on Linux: among your apps), XENIO's data in ~/.local/share/xenio, and Hermes Agent (github.com/NousResearch/hermes-agent), which Hermes' own installer puts in
# ~/.hermes when it is not there yet. Nothing needs your password.
set -eu

REPO_URL="${XENIO_REPO_URL:-https://github.com/tanishqnarula12/Xenio.git}"
DOWNLOADS="${XENIO_DOWNLOADS:-https://github.com/tanishqnarula12/Xenio/releases/download}"
RELEASE_VSIX="https://github.com/tanishqnarula12/Xenio/releases/latest/download/xenio-code.vsix"
HERMES_INSTALLER="https://hermesagent.com/install.sh"
BIN_DIR="$HOME/.local/bin"
LOGS="$HOME/Library/Logs"; [ "$(uname -s)" = Darwin ] || LOGS="${XDG_STATE_HOME:-$HOME/.local/state}/xenio"
LOG="${XENIO_INSTALL_LOG:-$LOGS/XENIO-install.log}"
STEP=0; STEPS=6; BUILDING=""
MAC=0; THIS=computer; if [ "$(uname -s)" = Darwin ]; then MAC=1; THIS=Mac; fi

say() { printf '  %s\n' "$*"; }
good() { printf '  \033[32m✓\033[0m %s\n' "$*"; }
warn() { WHY=""; printf '  \033[33m!\033[0m %s\n' "$*"; }
step() { STEP=$((STEP + 1)); printf '\n\033[1;35m[%s/%s]\033[0m \033[1m%s\033[0m\n' "$STEP" "$STEPS" "$*"; }
fail() {
  printf '\n\033[31m  XENIO could not be installed: %s\033[0m\n' "$*" >&2
  if [ -n "${WHY:-}" ] && [ -s "$LOG" ]; then  # what the program that failed said last
    printf '  Why:\n' >&2
    tail -n "+$WHY" "$LOG" | tr '\r' '\n' | grep -v '^[[:space:]]*$' | tail -n 4 | cut -c1-220 | sed 's/^[[:space:]]*/    /' >&2 || true
  fi
  if [ -s "$LOG" ]; then printf '  Details: %s\n' "$LOG" >&2; fi
  printf '  Run the same line again: it goes on where it stopped.\n' >&2
  printf '  Stuck? github.com/tanishqnarula12/Xenio/discussions\n' >&2
  exit 1
}

quietly() {  # "what it is doing" command...: its output goes to the log, a moving line shows it is alive
  _what="$1"; shift
  printf '\n== %s\n' "$_what" >>"$LOG"
  WHY=$(($(wc -l <"$LOG") + 1))  # where its output begins: fail shows the end of it
  if quietly_run "$@"; then WHY=""; else return 1; fi
}

twice() {  # like quietly, for what comes over weak internet
  quietly "$@" && return
  say "that broke off, trying once more..."; sleep 5
  quietly "$@"
}

quietly_run() {
  if [ ! -t 1 ]; then
    say "$_what..."
    "$@" >>"$LOG" 2>&1 </dev/null
    return
  fi
  "$@" >>"$LOG" 2>&1 </dev/null &
  _pid=$!; _s=0
  while kill -0 "$_pid" 2>/dev/null; do
    for _c in '⠋' '⠙' '⠸' '⠴' '⠦' '⠇'; do
      kill -0 "$_pid" 2>/dev/null || break
      printf '\r\033[K  \033[35m%s\033[0m %s \033[2m%ss\033[0m' "$_c" "$_what" "$((_s / 6))"
      _s=$((_s + 1)); sleep 0.16
    done
  done
  printf '\r\033[K'
  wait "$_pid"
}

download() {  # url file: weak internet is the normal case, so it goes on where it broke
  curl -fL --retry 6 --retry-delay 2 --retry-connrefused --connect-timeout 20 -C - -o "$2" "$1"
}

version_ok() { "$1" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null; }

find_python() {
  for p in python3.14 python3.13 python3.12 python3.11 python3; do
    if command -v "$p" >/dev/null 2>&1 && version_ok "$p"; then command -v "$p"; return 0; fi
  done
  return 1
}

git_works() { command -v git >/dev/null 2>&1 && git --version >/dev/null 2>&1; }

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

# ---- the parts -----------------------------------------------------------------------------------------------------------

check_mac() {
  [ "$(uname -m)" = arm64 ] || fail "XENIO needs a Mac with Apple silicon (M1 or newer)"
  _os="$(sw_vers -productVersion)"; _major="${_os%%.*}"
  [ "$_major" -ge 14 ] || fail "XENIO needs macOS 26, and this Mac has $_os: update it in System Settings > General"
  [ "$_major" -ge 26 ] || warn "XENIO is built and tested on macOS 26 and later; this Mac has $_os, so some parts may not work"
  _free="$(df -g "$HOME" | awk 'NR==2 {print $4}')"
  [ "${_free:-99}" -ge 6 ] || fail "XENIO and its voice need about 6 GB, and only $_free GB are free"
  good "macOS $_os, Apple silicon, $_free GB free"
}

apple_tools() {  # git, and the compiler for XENIO's own small Mac app
  if git_works && xcrun --find swiftc >/dev/null 2>&1; then good "Apple's Command Line Tools"; return 0; fi
  say "Apple's Command Line Tools are missing. A window from Apple opens now: click Install and accept."
  say "(This is the slowest part, and only once. You do not have to do anything here meanwhile.)"
  xcode-select --install >>"$LOG" 2>&1 || true
  _waited=0
  while ! { git_works && xcrun --find swiftc >/dev/null 2>&1; }; do
    [ "$_waited" -lt 3600 ] || fail "Apple's Command Line Tools did not arrive (xcode-select --install)"
    if [ -t 1 ]; then printf '\r\033[K  waiting for Apple... %s min' "$((_waited / 60))"; fi
    sleep 5; _waited=$((_waited + 5))
  done
  if [ -t 1 ]; then printf '\r\033[K'; fi
  good "Apple's Command Line Tools"
}

missing_on_linux() {  # what Linux itself has to bring; each one is for something that XENIO does
  _need=""
  "$ROOT/.venv/bin/python" -c 'import sounddevice' >/dev/null 2>&1 || _need="$_need sound"
  command -v bwrap >/dev/null 2>&1 || _need="$_need sandbox"
  command -v notify-send >/dev/null 2>&1 || _need="$_need notes"
  if [ -n "${WAYLAND_DISPLAY:-}" ]; then command -v wl-copy >/dev/null 2>&1 || _need="$_need wayland-clipboard"
  else command -v xclip >/dev/null 2>&1 || command -v xsel >/dev/null 2>&1 || _need="$_need clipboard"; fi
  command -v playerctl >/dev/null 2>&1 || _need="$_need music"
  /usr/bin/python3 -c 'import gi; gi.require_version("Atspi", "2.0"); from gi.repository import Atspi' >/dev/null 2>&1 || _need="$_need controls"
  echo "$_need"
}

package_names() {  # what those are called here
  for _x in $1; do
    case "$2:$_x" in
      apt-get:sound) echo libportaudio2 ;;      dnf:sound) echo portaudio ;;          pacman:sound) echo portaudio ;;     zypper:sound) echo libportaudio2 ;;
      *:sandbox) echo bubblewrap ;;
      apt-get:notes) echo libnotify-bin ;;      dnf:notes|pacman:notes) echo libnotify ;;                                 zypper:notes) echo libnotify-tools ;;
      *:wayland-clipboard) echo wl-clipboard ;; *:clipboard) echo xclip ;;            *:music) echo playerctl ;;
      apt-get:controls) echo python3-gi gir1.2-atspi-2.0 ;;                           dnf:controls) echo python3-gobject at-spi2-core ;;
      pacman:controls) echo python-gobject at-spi2-core ;;                            zypper:controls) echo python3-gobject typelib-1_0-Atspi-2_0 ;;
    esac
  done
}

linux_parts() {  # they need your password, so XENIO names them and you install them
  _need="$(missing_on_linux)"
  if [ -z "$_need" ]; then good "everything XENIO uses of this Linux"; return 0; fi
  for _pm in apt-get dnf pacman zypper; do
    command -v "$_pm" >/dev/null 2>&1 || continue
    _names="$(package_names "$_need" "$_pm" | tr '\n' ' ')"
    case "$_pm" in pacman) _do="pacman -S --needed" ;; *) _do="$_pm install" ;; esac
    warn "a few small things of your system are missing. XENIO works without them, only less well (for:$_need)."
    say "Bring them once, as administrator:  $_do $_names"
    return 0
  done
  warn "missing on this system:$_need (docs/WINDOWS_AND_LINUX.md says what each one is for)"
}

check_linux() {
  case "$(uname -m)" in x86_64|amd64|aarch64|arm64) ;; *) fail "XENIO needs a 64-bit Intel, AMD or ARM processor" ;; esac
  if ldd --version 2>&1 | grep -qi musl; then fail "XENIO's voice needs a Linux with glibc (Ubuntu, Debian, Fedora, Arch, openSUSE...). Its coding agent works here: --code-only"; fi
  _free="$(df -Pk "$HOME" | awk 'NR==2 {print int($4 / 1048576)}')"
  [ "${_free:-99}" -ge 6 ] || fail "XENIO and its voice need about 6 GB, and only $_free GB are free"
  git_works || fail "git is needed (for example: apt install git)"
  good "$(. /etc/os-release 2>/dev/null; echo "${PRETTY_NAME:-Linux}"), $_free GB free"
  if [ -n "${WAYLAND_DISPLAY:-}" ]; then
    say "This desktop runs on Wayland, which lets no app use your mouse and keyboard. XENIO talks, answers, opens apps and plays music here;"
    say "to let it also click and type for you, choose the \"Xorg\" session where you sign in to your computer."
  fi
}

clone_core() {  # the code without its pictures and film (docs/media: four fifths of the whole download)
  _part="$ROOT.part"
  rm -rf "$_part"
  git clone --depth 1 --filter=blob:none --no-checkout "$REPO_URL" "$_part" \
    && git -C "$_part" sparse-checkout set --no-cone '/*' '!/docs/media/' \
    && git -C "$_part" checkout --quiet \
    && mv "$_part" "$ROOT"  # whole or not at all: a broken one is never taken for XENIO
}

get_code() {
  HERE=""
  case "$0" in */install.sh|install.sh) HERE="$(cd "$(dirname "$0")" && pwd)" ;; esac
  if [ -n "$HERE" ] && [ -f "$HERE/app/code/cli.py" ]; then
    ROOT="$HERE"
  else
    ROOT="${XENIO_HOME:-$HOME/.local/share/xenio-app}"
    git_works || fail "git is needed ($(if [ "$(uname -s)" = Darwin ]; then echo "xcode-select --install"; else echo "for example: apt install git"; fi))"
    if [ -d "$ROOT/.git" ]; then
      UPGRADE=1
    else
      mkdir -p "$(dirname "$ROOT")"
      quietly "downloading XENIO" clone_core || fail "XENIO could not be downloaded: check the internet connection"
    fi
  fi
  if [ "$UPGRADE" = 1 ] && [ -d "$ROOT/.git" ]; then
    if [ -n "$(git -C "$ROOT" status --porcelain --untracked-files=no)" ]; then
      warn "you have changes of your own in $ROOT: not updated (commit or stash them first)"
    else
      quietly "updating XENIO" git -C "$ROOT" pull --ff-only --quiet || warn "XENIO could not be updated just now: going on with the version that is here"
    fi
  fi
  good "XENIO $(git -C "$ROOT" log -1 --format=%h 2>/dev/null) in $ROOT"
}

get_python() {
  if [ ! -x "$ROOT/.venv/bin/python" ] || ! version_ok "$ROOT/.venv/bin/python" || ! "$ROOT/.venv/bin/python" -m pip --version >/dev/null 2>&1; then
    if PY="$(find_python)" && quietly "making XENIO's own Python" "$PY" -m venv --clear "$ROOT/.venv"; then :
    else  # none that is new enough (a new Mac), or one without venv (Debian, Ubuntu): a private one, inside XENIO's folder
      if [ ! -x "$ROOT/.tools/uv" ]; then
        mkdir -p "$ROOT/.tools"
        twice "getting uv, which brings Python" sh -c "curl -fsSL --retry 5 https://astral.sh/uv/install.sh | env UV_UNMANAGED_INSTALL='$ROOT/.tools' sh" \
          || fail "Python could not be downloaded"
      fi
      # (uv waits 30 seconds for a slow connection otherwise)
      twice "getting Python (only for XENIO)" env UV_HTTP_TIMEOUT="${UV_HTTP_TIMEOUT:-120}" UV_HTTP_RETRIES="${UV_HTTP_RETRIES:-6}" UV_PYTHON_INSTALL_DIR="$ROOT/.tools/python" "$ROOT/.tools/uv" venv --clear --seed --python 3.14 \
        --python-preference only-managed "$ROOT/.venv" || fail "Python could not be set up"
    fi
  fi
  LOCK="$ROOT/requirements.lock"
  if [ "$CODE_ONLY" = 1 ]; then LOCK="$ROOT/requirements-code.lock"; fi
  _want="$(cat "$LOCK" | cksum)"
  if [ "$(cat "$ROOT/.venv/.xenio-packages" 2>/dev/null)" != "$_want" ]; then
    twice "installing XENIO's packages" "$ROOT/.venv/bin/python" -m pip install --disable-pip-version-check --retries 8 --timeout 30 -r "$LOCK" \
      || fail "XENIO's packages did not install"
    echo "$_want" >"$ROOT/.venv/.xenio-packages"
  fi
  if [ "$CODE_ONLY" = 1 ] && [ ! -d "$ROOT/ui/dist" ]; then : >"$ROOT/.venv/.code-only"; else rm -f "$ROOT/.venv/.code-only"; fi
  good "$("$ROOT/.venv/bin/python" --version) and XENIO's packages"
}

start_building() {  # the floating orb, the agents' browser: compiled here, while the rest downloads
  ( bash "$ROOT/native/orb/build.sh" && bash "$ROOT/native/hands/build.sh" ) >"$LOG.build" 2>&1 </dev/null &
  BUILDING=$!
}

finish_building() {
  if quietly "building XENIO's Mac app" sh -c "while kill -0 $BUILDING 2>/dev/null; do sleep 0.3; done" && wait "$BUILDING"; then
    good "XENIO's Mac app"
  else
    cat "$LOG.build" >>"$LOG"
    warn "XENIO's Mac app could not be built: $(grep -m1 -E 'error:|No macOS SDK' "$LOG.build" || echo "see $LOG")"
    warn "XENIO opens in your browser instead"
  fi
}

get_screens() {  # the interface: built by GitHub for exactly this version, or here when that is not there yet
  _tree="$(git -C "$ROOT" rev-parse HEAD:ui 2>/dev/null || echo none)"
  if [ -f "$ROOT/ui/dist/index.html" ] && { [ "$(cat "$ROOT/ui/dist/.xenio-build" 2>/dev/null)" = "$_tree" ] || [ -n "$HERE" ]; }; then
    good "XENIO's screens"; return 0
  fi
  _new="$ROOT/ui/.dist-new"
  rm -rf "$_new"; mkdir -p "$_new"
  if quietly "getting XENIO's screens" download "$DOWNLOADS/app-builds/ui-$_tree.tar.gz" "$_new/ui.tar.gz" && tar xzf "$_new/ui.tar.gz" -C "$_new" 2>>"$LOG" \
     && [ -f "$_new/dist/index.html" ]; then
    rm -rf "$ROOT/ui/dist"; mv "$_new/dist" "$ROOT/ui/dist"
  else
    get_node
    quietly "building XENIO's screens" sh -c "cd '$ROOT/ui' && npm ci --no-audit --no-fund && npx vite build" || fail "XENIO's screens could not be built"
  fi
  rm -rf "$_new"
  echo "$_tree" >"$ROOT/ui/dist/.xenio-build"
  good "XENIO's screens"
}

get_node() {  # only when the finished screens are not there
  if command -v npm >/dev/null 2>&1 && node -e 'process.exit(+process.versions.node.split(".")[0] >= 20 ? 0 : 1)' 2>/dev/null; then return 0; fi
  if [ ! -x "$ROOT/.tools/node/bin/node" ]; then
    _dir="https://nodejs.org/dist/latest-v22.x"; _tmp="$ROOT/.tools/node-new"
    rm -rf "$_tmp"; mkdir -p "$_tmp"
    curl -fsSL --retry 5 "$_dir/SHASUMS256.txt" -o "$_tmp/sums" 2>>"$LOG" || fail "Node.js could not be downloaded"
    _kind=darwin-arm64
    if [ "$MAC" = 0 ]; then case "$(uname -m)" in aarch64|arm64) _kind=linux-arm64 ;; *) _kind=linux-x64 ;; esac; fi
    _file="$(awk -v k="$_kind.tar.gz" 'index($2, k) {print $2}' "$_tmp/sums")"
    quietly "getting Node.js (only for XENIO)" download "$_dir/$_file" "$_tmp/$_file" || fail "Node.js could not be downloaded"
    (cd "$_tmp" && grep " $_file\$" sums | if command -v shasum >/dev/null 2>&1; then shasum -a 256 -c -; else sha256sum -c -; fi >>"$LOG" 2>&1) || fail "Node.js arrived damaged"
    tar xzf "$_tmp/$_file" -C "$_tmp"
    rm -rf "$ROOT/.tools/node"; mv "$_tmp/${_file%.tar.gz}" "$ROOT/.tools/node"; rm -rf "$_tmp"
  fi
  PATH="$ROOT/.tools/node/bin:$PATH"; export PATH
}

get_command() {
  mkdir -p "$BIN_DIR"
  if [ -e "$BIN_DIR/xenio" ] && [ ! -L "$BIN_DIR/xenio" ]; then
    fail "$BIN_DIR/xenio exists and is not a link: move it away, then run this again"
  fi
  chmod +x "$ROOT/bin/xenio" 2>/dev/null || true  # a checkout made where file modes are ignored loses the bit
  ln -sfn "$ROOT/bin/xenio" "$BIN_DIR/xenio"
  _v="$("$BIN_DIR/xenio" code --version 2>/dev/null)" || fail "the xenio command did not start: run $BIN_DIR/xenio code --version to see why"
  good "the xenio command ($_v)"
}

path_hint() {
  case ":$PATH:" in *":$BIN_DIR:"*) return 0 ;; esac
  _rc=.zshrc
  case "${SHELL:-}" in */bash) _rc=.bashrc ;; esac
  if [ -f "$HOME/$_rc" ] && grep -q '\.local/bin' "$HOME/$_rc"; then return 0; fi  # a new terminal has it
  say "To use 'xenio' in every terminal, run this once:"
  say "  echo 'export PATH=\"\$HOME/.local/bin:\$PATH\"' >> ~/$_rc"
}

get_key() {  # XENIO Code's one question, and whether its sandbox works here
  if [ "$(uname -s)" != Darwin ]; then
    _box="$(cd "$ROOT" && ./.venv/bin/python -c 'from app.foundry import sandbox; print(sandbox.why_not())' 2>>"$LOG")" || _box="the sandbox could not be tried (see $LOG)"
    if [ -n "$_box" ]; then warn "XENIO Code can read and edit, but not run anything yet: $_box"; else good "the sandbox (bubblewrap)"; fi
  fi
  if [ "$ASK" = 1 ] && (: </dev/tty) 2>/dev/null; then "$BIN_DIR/xenio" code --setup </dev/tty || true
  else say "Its key (one question, free to start): xenio code --setup"; fi
}

get_hermes() {
  PATH="$BIN_DIR:$PATH"; export PATH  # where Hermes puts its command
  if command -v hermes >/dev/null 2>&1; then good "Hermes Agent is already here"; return 0; fi
  say "Hermes Agent runs XENIO's chat. Its own installer brings it (the biggest download)."
  _h="$(mktemp -d)"
  curl -fsSL --retry 5 "$HERMES_INSTALLER" -o "$_h/install.sh" 2>>"$LOG" || fail "Hermes Agent could not be downloaded"
  quietly "installing Hermes Agent" bash "$_h/install.sh" --non-interactive --no-gateway-service --skip-computer-use || fail "Hermes Agent did not install"
  rm -rf "$_h"
  hash -r 2>/dev/null || true
  command -v hermes >/dev/null 2>&1 || fail "Hermes Agent was installed, but its command is not in $BIN_DIR"
  : >"${HERMES_HOME:-$HOME/.hermes}/.xenio-made-this"  # its model is XENIO's to choose (app/firstrun.py)
  good "Hermes Agent"
}

get_extension() {
  CLIS="$(unique_clis)"
  if [ -z "$CLIS" ]; then
    say "no VS Code, Cursor, Antigravity or Windsurf found: skipped (run this again after installing one)"; return 0
  fi
  VSIX="$ROOT/vscode/xenio-code.vsix"
  if [ ! -f "$VSIX" ]; then
    TMP_VSIX="$(mktemp -d)/xenio-code.vsix"
    if curl -fsSL --retry 3 "$RELEASE_VSIX" -o "$TMP_VSIX" 2>>"$LOG"; then
      VSIX="$TMP_VSIX"
    elif command -v npm >/dev/null 2>&1; then
      quietly "building the editor extension" sh -c "cd '$ROOT/vscode' && npm ci --silent && npm run --silent package" || { warn "the editor extension did not build"; return 0; }
    else
      warn "the editor extension could not be downloaded: run this again later"; return 0
    fi
  fi
  echo "$CLIS" | while IFS= read -r cli; do
    if "$cli" --install-extension "$VSIX" --force >>"$LOG" 2>&1 </dev/null; then good "XENIO Code in $(basename "$cli") (reload its window, then the X in the sidebar)"
    else warn "XENIO Code could not be added to $(basename "$cli")"; fi
  done
}

uninstall() {
  STEPS=1; step "Taking XENIO off this $THIS"
  if [ -L "$BIN_DIR/xenio" ]; then
    ROOT="$(dirname "$(dirname "$(readlink "$BIN_DIR/xenio")")")"
    rm "$BIN_DIR/xenio"; good "the xenio command"
  else ROOT="${XENIO_HOME:-$HOME/.local/share/xenio-app}"; fi
  unique_clis | while IFS= read -r cli; do
    "$cli" --uninstall-extension xenio.xenio-code >/dev/null 2>&1 </dev/null && good "XENIO Code in $(basename "$cli")" || true
  done
  if [ "$CODE_ONLY" = 0 ]; then
    if [ -f "$HOME/Applications/XENIO.app/Contents/MacOS/open-xenio" ]; then rm -r "$HOME/Applications/XENIO.app"; good "XENIO in Applications"; fi
    if [ "$MAC" = 0 ]; then _app="${XDG_DATA_HOME:-$HOME/.local/share}/applications/xenio.desktop"; if [ -f "$_app" ]; then rm "$_app"; good "XENIO among your apps"; fi; fi
    if command -v hermes >/dev/null 2>&1; then hermes plugins disable xenio-guard >/dev/null 2>&1 </dev/null && good "XENIO's part in Hermes (Hermes itself stays)" || true; fi
  fi
  say "Kept, because they are yours: XENIO's folder with your key ($ROOT) and your chats and memory (~/.local/share/xenio)."
  say "To delete them too, move both to the Trash."
  exit 0
}

# ---- all of it ------------------------------------------------------------------------------------------------------------

main() {
  EDITOR_TOO=1; UPGRADE=0; UNINSTALL=0; CODE_ONLY=0; ASK=1; HERE=""; ROOT=""
  for a in "$@"; do
    case "$a" in
      --code-only) CODE_ONLY=1 ;;
      --no-editor) EDITOR_TOO=0 ;;
      --no-questions) ASK=0 ;;
      --upgrade) UPGRADE=1 ;;
      --uninstall) UNINSTALL=1 ;;
      -h|--help) sed -n '2,21p' "$0" 2>/dev/null | sed 's/^# \{0,1\}//' || true; exit 0 ;;
      *) fail "unknown option $a" ;;
    esac
  done
  if [ "$UPGRADE" = 1 ] && [ -f "$(dirname "$0")/.venv/.code-only" ]; then CODE_ONLY=1; fi  # `xenio update` brings no more than was asked for
  mkdir -p "$(dirname "$LOG")"; : >"$LOG"
  [ "$(id -u)" != 0 ] || fail "run it as yourself, without sudo"
  if [ "$UNINSTALL" = 1 ]; then uninstall; fi

  if [ "$CODE_ONLY" = 1 ]; then
    STEPS=4
    step "XENIO Code"; get_code; get_python
    step "The xenio command"; get_command
    step "Your editor"; if [ "$EDITOR_TOO" = 1 ]; then get_extension; fi
    step "Your key"; get_key
    printf '\n'; good "Done. In a project folder: xenio code"
    path_hint
    say "XENIO itself (its voice, its hands on your $THIS): the same line without --code-only"
    return 0
  fi

  printf '\n  \033[1;35mXENIO\033[0m  an assistant that hears you and works on your %s\n' "$THIS"
  if [ "$MAC" = 1 ]; then
    step "Your Mac";                    check_mac; apple_tools
    step "XENIO";                       get_code; start_building
  else
    step "Your computer";               check_linux
    step "XENIO";                       get_code
  fi
  step "Python, only for XENIO";        get_python; get_command
  if [ "$MAC" = 1 ]; then
    step "The screens and the Mac app"; get_screens; finish_building
  else
    step "The screens";                 get_screens; linux_parts
  fi
  step "Hermes Agent";                  get_hermes
  step "Your key, and its first words"
  _ok=0
  if [ "$ASK" = 1 ] && (: </dev/tty) 2>/dev/null; then  # piped into sh, the script itself is on stdin: the answers come from the terminal
    "$BIN_DIR/xenio" setup --open </dev/tty || _ok=$?
  else
    "$BIN_DIR/xenio" setup --no-questions || _ok=$?
  fi
  printf '\n'
  if [ "$_ok" = 0 ]; then good "XENIO is installed."; else warn "XENIO is installed, and the lines above say what is left. Then run: xenio setup"; fi
  path_hint
  if [ "$MAC" = 1 ]; then _where="Spotlight"; else _where="your apps"; fi
  say "Open it: $_where > XENIO, or: xenio      Check it: xenio health      Update it: xenio update"
}

main "$@"
