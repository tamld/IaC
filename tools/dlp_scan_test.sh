#!/usr/bin/env bash
# Every sample must be blocked or allowed as listed. Runs in a throwaway repository.
set -uo pipefail
SRC="$(cd "$(dirname "$0")" && pwd)"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
cd "$TMP" && git init -q . && mkdir tools && cp "$SRC/dlp_scan.sh" tools/
echo 'secret-project-[a-z]+' > .dlp-denylist.local
FAILED=0; COUNT=0
check() { # expected(block|allow) file content
    COUNT=$((COUNT + 1)); mkdir -p "$(dirname "$2")"; printf '%s\n' "$3" > "$2"
    git add -f -- "$2"
    for mode in --staged --tree; do
        if bash tools/dlp_scan.sh "$mode" >/dev/null 2>&1; then got=allow; else got=block; fi
        [ "$got" = "$1" ] || { echo "FAIL [$mode] expected $1, got $got: $3"; FAILED=1; }
    done
    git rm -q -f --cached -- "$2"; rm -f -- "$2"
}
SAMPLE="$(echo A8f3 kd92 LmQp 77xZ 1vN0 b4Rt Yw6U e5Hs | tr -d ' ')"   # random, belongs to nothing
check block a.md   'host 192.168.10.5'
check block a.md   'gateway 192.168.3.1 camera vlan'
check block a.md   'mac BC:24:11:0A:0B:0C'
check block a.md   'path /Users/someone/project'
check block a.md   'path /home/someone/project'
check block a.md   'node CT121'
check block a.md   'node ct121 lower case'
check block a.md   'path services/ct121/compose.yml'
check block a.md   'mail someone@gmail.com'
check block a.md   'site app.labs4it.dev'
check block a.md   'see secret-project-alpha'
check block a.yml  "api_key: \"sk-$SAMPLE\""
check block .env   'A=1'
check block x/.env.local 'A=1'
check block a.md   'range 192.168.0.0/16 and host 192.168.10.5'
check block 'name with space.md' 'host 192.168.10.5'
check allow a.md   'example 192.168.1.100 and 10.0.0.5'
check allow a.md   'range 192.168.0.0/16'
check allow a.md   'path /home/ubuntu/app'
check allow a.md   'architecture and act 123'
check allow .env.example 'A=change-me'
[ "$FAILED" = 0 ] && echo "✅ $COUNT samples, both modes" || exit 1
