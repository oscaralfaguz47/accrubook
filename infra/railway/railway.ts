/**
 * Railway infrastructure as code for Accrubook (ADR 0007).
 *
 * Applied per environment with the Railway CLI, never edited in the dashboard:
 *   railway config plan --file infra/railway/railway.ts --environment staging
 * The image comes from ACCRUBOOK_IMAGE, always by digest (the one CI published and
 * attested), so every environment runs exactly the bytes that passed CI.
 * Secrets are set in Railway per environment and only declared here with preserve().
 */
import { defineRailway, image, preserve, project, service } from "railway/iac";

const ENVIRONMENTS = ["staging", "production"] as const;

// Only the image CI publishes, and only by digest: a tag can move, a digest cannot.
const IMAGE_PATTERN = /^ghcr\.io\/oscaralfaguz47\/accrubook\/backend@sha256:[0-9a-f]{64}$/;

// US East (Virginia), next to Neon's aws-us-east-1. Set when the service is created:
// `railway config plan` ignores later region changes (ADR 0007, fact 8).
const REGION = "us-east4-eqdc4a";

function imageFromEnvironment(): string {
  const ref = process.env.ACCRUBOOK_IMAGE ?? "";
  if (!IMAGE_PATTERN.test(ref)) {
    throw new Error(
      "ACCRUBOOK_IMAGE must be ghcr.io/oscaralfaguz47/accrubook/backend@sha256:<64 hex " +
        "characters>, the digest CI published. Tags are not accepted.",
    );
  }
  return ref;
}

export default defineRailway((ctx) => {
  const environment = ENVIRONMENTS.find((name) => ctx.isEnvironment(name));
  if (environment === undefined) {
    throw new Error(`Unknown Railway environment; expected one of: ${ENVIRONMENTS.join(", ")}.`);
  }
  const isProduction = environment === "production";

  const api = service("api", {
    source: image(imageFromEnvironment(), { autoUpdates: { type: "disabled" } }),
    // Migrations over Neon's direct endpoint, before the new version takes traffic.
    preDeploy: "/app/bin/predeploy",
    // Readiness (checks the database). Railway's default timeout is 300 seconds.
    healthcheck: "/api/health/",
    healthcheckTimeout: 120,
    replicas: { [REGION]: 1 },
    deploy: {
      // Staging sleeps when idle; production never does (needs the Hobby plan).
      sleepApplication: !isProduction,
    },
    env: {
      // gunicorn's port (the Dockerfile default), fixed so the generated domain and the
      // health check target a known port instead of whatever Railway would inject.
      PORT: "8000",
      // Fixed per environment, never derived from the CPU count (ADR 0007, fact 12).
      GUNICORN_WORKERS: "2",
      DJANGO_DEBUG: "false",
      DJANGO_HTTPS_ONLY: "true",
      DJANGO_LOG_JSON: "true",
      DJANGO_API_DOCS_ENABLED: isProduction ? "false" : "true",
      // Railway resolves ${{...}} to the service's public domain at deploy time. Once a custom
      // domain exists, RAILWAY_PUBLIC_DOMAIN names it instead of the generated host (staging,
      // Deploy run 49319000895: the generated host answered 400). Each environment's generated
      // host stays listed by name until its switch is verified and contracted (#53). Production
      // lists its custom domain before it is added in Railway, so that step needs no new
      // deploy, and its generated host keeps working when RAILWAY_PUBLIC_DOMAIN moves.
      DJANGO_ALLOWED_HOSTS: isProduction
        ? "${{RAILWAY_PUBLIC_DOMAIN}},api-production-b56116b0.up.railway.app," +
          "api.accrubook.com,healthcheck.railway.app"
        : "${{RAILWAY_PUBLIC_DOMAIN}},api-staging-35e97a35.up.railway.app," +
          "api.accrubook-staging.com,healthcheck.railway.app",
      // The SPA's exact origin on Cloudflare (one account per environment, ADR 0007). No
      // origin patterns: preview URLs are off, so nothing else may call the API.
      // Staging lists its custom domain and keeps its workers.dev origin until the switch is
      // complete (#53).
      CORS_ALLOWED_ORIGINS: isProduction
        ? "https://accrubook.accrubook.workers.dev"
        : "https://accrubook-staging.com,https://accrubook-staging.accrubook-staging.workers.dev",
      // Secrets: set in Railway per environment, never in this file.
      DJANGO_SECRET_KEY: preserve(),
      DATABASE_URL: preserve(),
      DATABASE_DIRECT_URL: preserve(),
    },
  });

  return project("accrubook", { resources: [api] });
});
