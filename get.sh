#!/bin/sh
# Novel Co-Writer: install the `novel` command without touching the system Python.
#
#   curl -fsSL https://novelcowriter.com/get.sh | sh
#
# Everything below is POSIX sh. No sudo, no system site-packages, no surprises:
# pipx when it exists, otherwise a private venv under $NCW_PREFIX.
set -eu

VERSION="${NCW_VERSION:-}"
PREFIX="${NCW_PREFIX:-$HOME/.local}"
PREFIX_SET=0
[ -n "${NCW_PREFIX:-}" ] && PREFIX_SET=1
FROM=""
WANT_SYNC=0
DRY=0
USE_PIPX=1

usage() {
    cat <<'EOF'
Usage: get.sh [options]

Install `novel` and `novel-web` for the current user.

  --version X.Y.Z   install a specific release (default: newest on PyPI)
  --prefix DIR      install here instead of ~/.local (implies the venv path)
  --sync            also install the E2EE sync extra (cryptography)
  --from PATH|URL   install from a local path or git URL instead of PyPI
  --no-pipx         always use a private venv, even when pipx is installed
  --dry-run         print what would happen and change nothing
  -h, --help        this help

Environment: NCW_PREFIX, NCW_VERSION.
After installing, add the bin directory to PATH if the script says so.
Uninstall: rm -rf "$NCW_PREFIX/novel-co-writer" "$NCW_PREFIX/bin/novel" "$NCW_PREFIX/bin/novel-web"
EOF
}

say() { printf '%s\n' "$*"; }
die() { printf 'error: %s\n' "$*" >&2; exit 1; }
run() {
    if [ "$DRY" -eq 1 ]; then
        printf '  would run: %s\n' "$*"
    else
        "$@"
    fi
}

while [ $# -gt 0 ]; do
    case "$1" in
        --version) VERSION="${2:-}"; [ -n "$VERSION" ] || die "--version needs a value"; shift 2 ;;
        --prefix)  PREFIX="${2:-}";  [ -n "$PREFIX" ]  || die "--prefix needs a value";  PREFIX_SET=1; shift 2 ;;
        --from)    FROM="${2:-}";    [ -n "$FROM" ]    || die "--from needs a value";    shift 2 ;;
        --sync)    WANT_SYNC=1; shift ;;
        --no-pipx) USE_PIPX=0; shift ;;
        --dry-run) DRY=1; shift ;;
        -h|--help) usage; exit 0 ;;
        *) die "unknown option: $1 (try --help)" ;;
    esac
done

PY=""
for cand in python3 python; do
    if command -v "$cand" >/dev/null 2>&1; then
        if "$cand" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)' 2>/dev/null; then
            PY="$cand"
            break
        fi
    fi
done
[ -n "$PY" ] || die "Python 3.9+ not found. Install it first: apt-get install python3 (Debian/Ubuntu), brew install python (macOS), pkg install python (Termux)."
say "python: $("$PY" -c 'import sys; print(sys.version.split()[0])') ($(command -v "$PY"))"

SPEC="novel-co-writer"
if [ -n "$FROM" ]; then
    SPEC="$FROM"
elif [ -n "$VERSION" ]; then
    SPEC="novel-co-writer==$VERSION"
fi
[ "$WANT_SYNC" -eq 1 ] && SPEC="$SPEC[sync]"

# An explicit --prefix means "put it exactly here", so the deterministic venv path
# wins: pipx would install into its own home and silently ignore the flag.
if [ "$USE_PIPX" -eq 1 ] && [ "$PREFIX_SET" -eq 0 ] && command -v pipx >/dev/null 2>&1; then
    say "method: pipx"
    if [ "$DRY" -eq 0 ]; then
        pipx install --force "$SPEC"
    else
        run pipx install --force "$SPEC"
    fi
    BIN="$(pipx environment --value PIPX_BIN_DIR 2>/dev/null || printf '%s' "$HOME/.local/bin")"
else
    say "method: private venv under $PREFIX/novel-co-writer"
    VENV="$PREFIX/novel-co-writer/venv"
    BIN="$PREFIX/bin"
    run mkdir -p "$PREFIX/novel-co-writer" "$BIN"
    if [ "$DRY" -eq 0 ]; then
        if [ ! -x "$VENV/bin/python" ]; then
            "$PY" -m venv "$VENV" || die "python3 -m venv failed. On Debian/Ubuntu: apt-get install python3-venv, or install pipx."
        fi
        "$VENV/bin/python" -m pip install --quiet --upgrade pip
        "$VENV/bin/python" -m pip install --quiet --upgrade "$SPEC"
    else
        run "$PY" -m venv "$VENV"
        run "$VENV/bin/python" -m pip install --upgrade "$SPEC"
    fi
    for cmd in novel novel-web; do
        if [ "$DRY" -eq 0 ]; then
            [ -x "$VENV/bin/$cmd" ] || die "$cmd missing after install"
            ln -sf "$VENV/bin/$cmd" "$BIN/$cmd"
        else
            run ln -sf "$VENV/bin/$cmd" "$BIN/$cmd"
        fi
    done
fi

if [ "$DRY" -eq 1 ]; then
    say "dry run: nothing was changed."
    exit 0
fi

[ -x "$BIN/novel" ] || die "install finished but $BIN/novel is missing"
say "installed: $("$BIN/novel" --version)"

case ":$PATH:" in
    *":$BIN:"*) ;;
    *) say ""
       say "Add it to PATH (one line, append to ~/.profile or ~/.zshrc):"
       say "  export PATH=\"$BIN:\$PATH\""
       say "Then open a new shell and run: novel --version" ;;
esac

say ""
say "Next: novel init ./my-novel --title \"Title\" --author \"Name\""
command -v pandoc >/dev/null 2>&1 || say "Note: pandoc is needed for 'novel build' (apt-get install pandoc)."