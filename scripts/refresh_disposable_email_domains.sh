#!/usr/bin/env bash
# Refresh the disposable-address list sign-up refuses (EmailPolicy, DISPOSABLE_DOMAIN).
# Source: disposable/disposable-email-domains (MIT). Review the diff before merging:
# a mainstream provider appearing in it would lock real people out of sign-up.
set -euo pipefail
repo=disposable/disposable-email-domains
out="$(cd "$(dirname "$0")/.." && pwd)/lemma-backend/app/modules/identity/data/disposable_email_domains.txt"
sha=$(curl -sSf "https://api.github.com/repos/$repo/commits/master" | python3 -c 'import json,sys;print(json.load(sys.stdin)["sha"])')
tmp=$(mktemp)
curl -sSfL "https://raw.githubusercontent.com/$repo/$sha/domains.txt" -o "$tmp"
if grep -vqE '^[a-z0-9.-]+$' "$tmp"; then echo "unexpected line in the list" >&2; exit 1; fi
for major in gmail.com googlemail.com outlook.com hotmail.com live.com yahoo.com icloud.com me.com proton.me protonmail.com aol.com zoho.com gmx.com yandex.com; do
  if grep -qx "$major" "$tmp"; then echo "refusing: $major is in the list" >&2; exit 1; fi
done
{
  echo "# disposable/disposable-email-domains domains.txt (MIT, (c) 2017 Andrei Simionescu),"
  echo "# https://github.com/$repo at $sha, fetched $(date -u +%F)."
  echo "# Refresh: scripts/refresh_disposable_email_domains.sh. Exceptions go in"
  echo "# AUTH_DISPOSABLE_EMAIL_ALLOWLIST, never as edits to this file."
  LC_ALL=C sort -u "$tmp"
} > "$out"
rm -f "$tmp"
echo "wrote $(grep -vc '^#' "$out") domains to $out"
