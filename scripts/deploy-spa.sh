#!/usr/bin/env bash
# Deploys one SPA build to one Cloudflare environment (ADR 0007). Before anything reaches
# Cloudflare, it verifies that CI attested the build archive on main from the given commit.
# Usage: scripts/deploy-spa.sh <environment> <spa-archive.tar.gz> <commit-sha>
# Needs CLOUDFLARE_API_TOKEN, an API token for that environment's Cloudflare account only, gh
# signed in (GH_TOKEN in CI), and Wrangler installed (make cloudflare-install).
set -euo pipefail

usage="usage: scripts/deploy-spa.sh <environment> <spa-archive.tar.gz> <commit-sha>"
environment="${1:?$usage}"
archive="${2:?$usage}"
commit="${3:?$usage}"

# Trust anchors: fixed here, never read from the environment, so a changed variable cannot
# point the gate at another build, repository, workflow, account or API.
repo="oscaralfaguz47/accrubook"
signer_workflow="$repo/.github/workflows/ci.yml"
root="$(cd "$(dirname "$0")/.." && pwd)"
dist="$root/frontend/dist" # the assets directory in infra/cloudflare/wrangler.jsonc
wrangler="$root/infra/cloudflare/node_modules/.bin/wrangler"

fail() {
  echo "$*" >&2
  exit 1
}

# Each environment has its own Cloudflare account (so its token cannot reach the other), its
# own site and its own API.
case "$environment" in
  staging)
    account_id="fd32f91528bfdae179e09eb6316a2d92"
    # Custom domains, same site, so the session cookie reaches the API (ADR 0008).
    site_url="https://accrubook-staging.com"
    api_url="https://api.accrubook-staging.com"
    ;;
  production)
    account_id="30cee8d54cc34935c9f06d74f8494203"
    site_url="https://accrubook.accrubook.workers.dev"
    api_url="https://api-production-b56116b0.up.railway.app"
    ;;
  *) fail "Unknown environment '$environment'; expected staging or production." ;;
esac
[ -f "$archive" ] || fail "The SPA archive '$archive' does not exist."
[[ "$commit" =~ ^[0-9a-f]{40}$ ]] ||
  fail "The commit must be a full 40-character SHA; got '$commit'."
[ -n "${CLOUDFLARE_API_TOKEN:-}" ] ||
  fail "CLOUDFLARE_API_TOKEN is not set; export the API token for the $environment account."
# A Global API Key reaches every account of the login. Refuse it, so a deploy can only run
# with a token scoped to one account.
[ -z "${CLOUDFLARE_API_KEY:-}" ] && [ -z "${CLOUDFLARE_EMAIL:-}" ] ||
  fail "CLOUDFLARE_API_KEY or CLOUDFLARE_EMAIL is set; deploy with an API token only."
[ -x "$wrangler" ] || fail "Wrangler is not installed; run make cloudflare-install."
[ ! -e "$dist" ] || fail "$dist already exists; remove it, so only the attested build is deployed."
# How long the live checks retry while Cloudflare propagates and a sleeping API wakes up. Not a
# trust anchor: it cannot change what is deployed, so tests may shorten it.
wait_seconds="${SPA_DEPLOY_WAIT_SECONDS:-300}"
[[ "$wait_seconds" =~ ^[0-9]+$ ]] ||
  fail "SPA_DEPLOY_WAIT_SECONDS must be a whole number of seconds; got '$wait_seconds'."

# Provenance gate: CI's own workflow, on main, from this exact commit, on a GitHub-hosted
# runner. Any non-zero exit from gh stops the deploy (gh help exit-codes).
echo "Verifying the provenance of $(basename "$archive")"
if ! gh attestation verify "$archive" \
  --repo "$repo" \
  --source-ref refs/heads/main \
  --source-digest "$commit" \
  --signer-workflow "$signer_workflow" \
  --deny-self-hosted-runners >/dev/null; then
  fail "Attestation check failed: $archive was not built by $signer_workflow on main from $commit. Nothing was deployed."
fi
echo "Provenance verified: built by $signer_workflow on refs/heads/main from $commit."

# The attested files, plus this environment's config.json and _headers (they refuse a build
# that already contains either).
mkdir "$dist"
tar --extract --gzip --no-same-owner --file "$archive" --directory "$dist"
node "$root/frontend/deploy/writeDeployFiles.ts" "$dist" "$api_url"

export CLOUDFLARE_ACCOUNT_ID="$account_id" WRANGLER_SEND_METRICS=false
"$wrangler" deploy --config "$root/infra/cloudflare/wrangler.jsonc" --env "$environment" \
  --tag "$commit" --message "CI deploy of $commit" ||
  fail "wrangler deploy failed for $environment; see its message above."

# Live checks on the public URLs, retried until the time limit: Cloudflare takes a moment to
# serve a new version, and the staging API sleeps when idle (ADR 0007, fact 24).
deadline=$((SECONDS + wait_seconds))
retry() { # description, then a command that succeeds when the check passes
  local description="$1"
  shift
  until "$@"; do
    [ "$SECONDS" -lt "$deadline" ] || fail "Timed out after ${wait_seconds}s: $description."
    sleep 5
  done
  echo "OK: $description."
}
headers() { curl --fail --silent --show-error --max-time 10 --proto '=https' --dump-header - --output /dev/null "$@"; }
has_header() { # url, header line (case-insensitive name, exact value)
  headers "$1" | tr -d '\r' | grep --quiet --ignore-case --fixed-strings --line-regexp "$2"
}
serves_config() {
  [ "$(curl --fail --silent --max-time 10 --proto '=https' "$site_url/config.json" | jq -r .apiBaseUrl)" = "$api_url" ]
}
csp="Content-Security-Policy: default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; connect-src 'self' $api_url; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'; upgrade-insecure-requests"
# The API's CORS answer for one Origin: its Access-Control-Allow-Origin value, or "none". A failed
# request fails, so an API that is down never counts as "refused".
allowed_origin() {
  local response
  response="$(headers --header "Origin: $1" "$api_url/api/health/")" || return 1
  printf '%s\n' "$response" | tr -d '\r' |
    awk -F': ' 'tolower($1) == "access-control-allow-origin" { print $2; found = 1 } END { if (!found) print "none" }'
}
cors_allows_site() {
  local got
  got="$(allowed_origin "$site_url")" || return 1
  [ "$got" = "$site_url" ]
}
cors_refuses_look_alike() {
  local got
  got="$(allowed_origin "$site_url.evil.example")" || return 1
  [ "$got" = "none" ]
}

retry "$site_url/config.json points to $api_url" serves_config
retry "$site_url/ sends the Content-Security-Policy" has_header "$site_url/" "$csp"
# A deep link gets index.html (SPA fallback), and the headers apply to it too.
retry "a deep link gets the SPA with its Content-Security-Policy" \
  has_header "$site_url/currencies/check-$commit" "$csp"
retry "$site_url/ refuses to be framed" has_header "$site_url/" "X-Frame-Options: DENY"
retry "$site_url/config.json is never cached" has_header "$site_url/config.json" "Cache-Control: no-store"
retry "the API allows $site_url" cors_allows_site
retry "the API refuses the look-alike $site_url.evil.example" cors_refuses_look_alike
echo "Deployed the SPA from $commit to $environment: $site_url"
