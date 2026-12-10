#!/usr/bin/env bash
# Deploys one backend image to one Railway environment (ADR 0007). Before anything
# reaches Railway, it verifies that CI attested the image on main from the given commit.
# Usage: scripts/deploy-railway.sh <environment> <sha256:digest> <commit-sha>
# Needs RAILWAY_TOKEN, a Railway project token scoped to that environment, and gh signed in
# (GH_TOKEN in CI).
set -euo pipefail

usage="usage: scripts/deploy-railway.sh <environment> <sha256:digest> <commit-sha>"
environment="${1:?$usage}"
digest="${2:?$usage}"
commit="${3:?$usage}"

# Trust anchors: fixed here, never read from the environment, so a changed variable
# cannot point the gate at another image, repository or workflow.
image="ghcr.io/oscaralfaguz47/accrubook/backend"
repo="oscaralfaguz47/accrubook"
signer_workflow="$repo/.github/workflows/ci.yml"

fail() {
  echo "$*" >&2
  exit 1
}

# Each environment's public health URL, fixed here like the trust anchors above: railway config
# does not manage domains (ADR 0007, fact 27).
case "$environment" in
  staging) health_url="https://api-staging-35e97a35.up.railway.app/api/health/" ;;
  production) health_url="https://api-production-b56116b0.up.railway.app/api/health/" ;;
  *) fail "Unknown environment '$environment'; expected staging or production." ;;
esac
[[ "$digest" =~ ^sha256:[0-9a-f]{64}$ ]] ||
  fail "The digest must be sha256:<64 hex characters>; got '$digest'."
[[ "$commit" =~ ^[0-9a-f]{40}$ ]] ||
  fail "The commit must be a full 40-character SHA; got '$commit'."
[ -n "${RAILWAY_TOKEN:-}" ] ||
  fail "RAILWAY_TOKEN is not set; export a Railway project token for $environment."
# An account or workspace token reaches every environment. Refuse it, so a deploy can only
# run with a token scoped to one environment (ADR 0007).
[ -z "${RAILWAY_API_TOKEN:-}" ] ||
  fail "RAILWAY_API_TOKEN is set; deploy with a project token (RAILWAY_TOKEN) only."
# How long to wait for Railway to run the image, and again for the API to answer. Not a trust
# anchor: it cannot change what is deployed, so tests may shorten it.
wait_seconds="${RAILWAY_DEPLOY_WAIT_SECONDS:-600}"
[[ "$wait_seconds" =~ ^[0-9]+$ ]] ||
  fail "RAILWAY_DEPLOY_WAIT_SECONDS must be a whole number of seconds; got '$wait_seconds'."

# Provenance gate: CI's own workflow, on main, from this exact commit, on a GitHub-hosted
# runner. Only fields from the signing certificate are checked, which the workflow cannot
# forge. Any non-zero exit from gh stops the deploy (gh help exit-codes).
echo "Verifying the provenance of $image@$digest"
if ! gh attestation verify "oci://$image@$digest" \
  --repo "$repo" \
  --source-ref refs/heads/main \
  --source-digest "$commit" \
  --signer-workflow "$signer_workflow" \
  --deny-self-hosted-runners >/dev/null; then
  fail "Attestation check failed: $image@$digest was not built by $signer_workflow on main from $commit. Nothing was deployed."
fi
echo "Provenance verified: built by $signer_workflow on refs/heads/main from $commit."

# Railway: plan, and apply only when the plan has changes. Never --confirm-destructive: a
# plan that removes a service or a variable makes apply exit non-zero, and a person applies
# it on purpose (ADR 0007). Variable values stay redacted in the plan output.
export RAILWAY_NO_AUTO_UPDATE=1
export ACCRUBOOK_IMAGE="$image@$digest"
config="$(cd "$(dirname "$0")/.." && pwd)/infra/railway/railway.ts"

plan_status=0
railway config plan --file "$config" --environment "$environment" --detailed-exit-code ||
  plan_status=$?
case "$plan_status" in
  0) echo "Railway's $environment configuration already uses $ACCRUBOOK_IMAGE; nothing to apply." ;;
  2)
    railway config apply --file "$config" --environment "$environment" --yes ||
      fail "railway config apply failed for $environment; see its message above."
    ;;
  *) fail "railway config plan failed for $environment (exit code $plan_status)." ;;
esac

# Railway: wait until the newest deployment of api runs this exact image. apply returns while
# the deployment is still starting, and Railway reports statuses its docs do not list
# (INITIALIZING), so known-good statuses pass, known-bad ones fail, and any other status keeps
# waiting until the time limit.
deadline=$((SECONDS + wait_seconds))
echo "Waiting up to ${wait_seconds}s for Railway to run $ACCRUBOOK_IMAGE in $environment."

while :; do
  # The newest deployment comes first. A missing field prints "none". A deployment that failed
  # before it ran, for example in the pre-deploy, records the image reference but no digest
  # (ADR 0007, fact 43), so either field identifies it and a failed migration fails fast.
  latest="$(railway deployment list --service api --environment "$environment" --limit 1 --json |
    jq -r '(.[0] // {}) | [.id // "none", .status // "none", .meta.imageDigest // "none", .meta.image // "none"] | join(" ")')" ||
    fail "Could not read the deployments of api in $environment."
  read -r deployment_id status running_digest running_image <<<"$latest"

  if [ "$running_digest" = "$digest" ] || [ "$running_image" = "$ACCRUBOOK_IMAGE" ]; then
    case "$status" in
      SUCCESS | SLEEPING)
        echo "Deployment $deployment_id runs $digest ($status)."
        break
        ;;
      FAILED | CRASHED | REMOVED | SKIPPED)
        fail "Deployment $deployment_id of $digest ended as $status. Read its logs with: railway logs --build $deployment_id (or --deployment)."
        ;;
    esac
  fi

  [ "$SECONDS" -lt "$deadline" ] ||
    fail "Timed out after ${wait_seconds}s: the newest deployment is $deployment_id ($status, $running_digest), not a healthy $digest."
  sleep 10
done

# The API must answer on its public domain, through Railway's proxy and TLS. The first request
# to a sleeping service may get a 502 (ADR 0007, fact 24), so each attempt is a fresh request
# until the time limit. The body is checked too: a redirect is not an error for curl.
deadline=$((SECONDS + wait_seconds))
echo "Checking $health_url"
until response="$(curl --fail --silent --show-error --max-time 10 --proto '=https' "$health_url")" &&
  [[ "$response" == *'"status": "ok"'* ]]; do
  [ "$SECONDS" -lt "$deadline" ] ||
    fail "Timed out after ${wait_seconds}s: $health_url did not report ok (last body: '${response:-none}')."
  sleep 5
done
echo "Deployed $ACCRUBOOK_IMAGE to $environment; $health_url reports ok."
