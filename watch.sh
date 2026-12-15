#!/usr/bin/env bash
# Checks each site in sites.txt. A site counts as down if it does not answer 200 (after redirects)
# within 20 seconds, on two tries a minute apart. Pushes one ntfy alert listing what is down, then fails the run.
set -u
cd "$(dirname "$0")"
TOPIC="${NTFY_TOPIC:-}"  # repo secret; never written in this repo
check() { curl -sL -o /dev/null -m 20 -A "OTG-site-watch" -w '%{http_code}' "$1" 2>/dev/null || true; }
mapfile -t SITES < <(grep -E '^https?://' sites.txt)
down=()
for u in "${SITES[@]}"; do
  c=$(check "$u"); echo "$c  $u"
  [ "$c" = "200" ] || down+=("$u")
done
[ ${#down[@]} -eq 0 ] && { echo "All ${#SITES[@]} sites up."; exit 0; }
sleep 60
still=()
for u in "${down[@]}"; do
  c=$(check "$u"); echo "retry $c  $u"
  [ "$c" = "200" ] || still+=("$u ($c)")
done
[ ${#still[@]} -eq 0 ] && { echo "Recovered on retry."; exit 0; }
msg=$(printf '%s\n' "${still[@]}")
if [ ${#still[@]} -ge 3 ]; then hint="Several sites down at once: likely a Cloudflare outage. See RUNBOOK.md in otg-deploy-v2 (tools/backup/)"; else hint="Check the site and Cloudflare status (cloudflarestatus.com)."; fi
if [ -n "$TOPIC" ]; then
  curl -s -m 15 -H "Title: Site down (${#still[@]} of ${#SITES[@]})" -H "Priority: high" -H "Tags: rotating_light" \
    -d "$msg
$hint" "https://ntfy.sh/$TOPIC" >/dev/null || echo "ntfy push failed"
fi
echo "::error::Down: $msg"
exit 1
