#!/usr/bin/env bash
# Leak gate shared by the pre-commit hook and CI.
#   tools/dlp_scan.sh --staged   added lines of the staged files
#   tools/dlp_scan.sh --tree     every tracked file
# Fails closed: a missing scanner is an error, not a pass.
#
# Generic patterns live here. Names that would themselves leak (private domains,
# repositories, people) belong in the untracked file .dlp-denylist.local, one
# extended regular expression per line.
set -euo pipefail

MODE="${1:---staged}"
ROOT="$(git rev-parse --show-toplevel)"
cd "$ROOT"

# This file, its test, and the hook must name the patterns they look for.
SELF='^(tools/dlp_scan(_test)?\.sh|\.githooks/.*)$'

NAMES=()
REGEX=()
rule() { NAMES+=("$1"); REGEX+=("$2"); }
rule "private subnet (use 10.0.0.x or 192.168.1.x in examples)" '(^|[^0-9.])192\.168\.([02-9]|1[0-9]+|[2-9][0-9]+)\.[0-9]+([^0-9]|$)'
rule "MAC address" '(^|[^0-9A-Fa-f:])([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}([^0-9A-Fa-f:]|$)'
rule "container ID" '(^|[^A-Za-z0-9])[Cc][Tt]-?[0-9]{3}([^0-9]|$)'
rule "personal home path" '(/Users|/home)/[A-Za-z][A-Za-z0-9._-]*'
rule "personal mailbox" '[A-Za-z0-9._%+-]+@(gmail|outlook|hotmail|yahoo|icloud)\.com'
rule "internal domain" 'labs4it\.dev'
rule "internal codename" '(^|[^A-Za-z])(Xoai|Dynacat|Orca)([^A-Za-z]|$)'

# Values that are public or generic by nature.
ALLOW='/home/(ubuntu|vagrant|user|debian)([^A-Za-z0-9._-]|$)|192\.168\.0\.0/16|(00:){5}00|([Ff]{2}:){5}[Ff]{2}'

if [ -f .dlp-denylist.local ]; then
    while IFS= read -r line; do
        case "$line" in ''|'#'*) ;; *) rule "local denylist" "$line" ;; esac
    done < .dlp-denylist.local
fi

VIOLATIONS=0
fail() { echo "❌ $1"; VIOLATIONS=$((VIOLATIONS + 1)); }

list_files() {
    if [ "$MODE" = "--staged" ]; then
        git diff --cached --name-only -z --diff-filter=ACMR
    else
        git ls-files -z
    fi
}

content() {
    if [ "$MODE" = "--staged" ]; then
        git diff --cached -U0 --no-color --no-ext-diff -- "$1" | grep -aE '^\+' | grep -avE '^\+\+\+ ' | cut -c2- || true
    else
        cat -- "$1"
    fi
}

while IFS= read -r -d '' file; do
    if [[ "$file" =~ (^|/)\.env($|\.) && ! "$file" =~ \.example$ ]]; then
        fail "$file: environment file, only .example templates are allowed"
    fi
    [[ "$file" =~ $SELF ]] && continue
    if [ "$MODE" = "--tree" ] && { [ ! -f "$file" ] || ! grep -qI . "$file"; }; then continue; fi
    text="$(content "$file" | tr -d '\000')"
    [ -z "$text" ] && continue
    for i in "${!REGEX[@]}"; do
        # Remove allowed values first, so they cannot hide a violation on the same line.
        if hits="$(printf '%s\n' "$text" | sed -E "s#${ALLOW}# #g" | grep -nE -- "${REGEX[$i]}")"; then
            fail "$file: ${NAMES[$i]}"
            printf '%s\n' "$hits" | head -3 | cut -c1-120 | sed 's/^/     /'
        fi
    done
done < <(list_files)

if ! command -v gitleaks >/dev/null 2>&1; then
    fail "gitleaks is not installed: https://github.com/gitleaks/gitleaks"
elif [ "$MODE" = "--staged" ]; then
    gitleaks git --staged --no-banner --redact=100 --log-level error . || fail "gitleaks found a secret in the staged changes"
else
    gitleaks dir --no-banner --redact=100 --log-level error . || fail "gitleaks found a secret in the tree"
fi

if [ "$VIOLATIONS" -gt 0 ]; then
    echo "🚨 BLOCKED: $VIOLATIONS finding(s). Replace real values with placeholders."
    exit 1
fi
echo "✅ Leak gate passed ($MODE)."
