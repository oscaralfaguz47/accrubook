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

case "$environment" in
  staging | production) ;;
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
