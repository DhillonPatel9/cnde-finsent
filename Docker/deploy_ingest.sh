#!/usr/bin/env bash
# =====================================================================
# Step 9b: Deploy the daily ingestion container to Cloud Run Jobs and
# schedule it with Cloud Scheduler. Safe to rerun (updates in place).
#
# Prerequisites: gcloud logged in as a project Owner/Editor, Docker
# Desktop running, .env filled in at the repo root.
# Usage (from repo root):  bash Docker/deploy_ingest.sh
# =====================================================================
set -euo pipefail
cd "$(dirname "$0")/.."

env_get() { grep -E "^$1=" .env | head -n1 | cut -d= -f2-; }

PROJECT_ID=$(gcloud config get-value project 2>/dev/null)
REGION=us-central1
REPO=cnde
JOB=daily-ingest
IMAGE="$REGION-docker.pkg.dev/$PROJECT_ID/$REPO/$JOB:latest"
SA_NAME=ingest-runner
SA="$SA_NAME@$PROJECT_ID.iam.gserviceaccount.com"
SCHEDULE="0 20 * * 1-5"   # 8:00 PM New York time, Monday-Friday (after prices finalize)

BUCKET=$(env_get GCS_BUCKET)
INSTANCE_CONN=$(env_get INSTANCE_CONNECTION_NAME)
DB_USER=$(env_get DB_USER)
DB_NAME=$(env_get DB_NAME)
for v in PROJECT_ID BUCKET INSTANCE_CONN DB_USER DB_NAME; do
  [ -n "${!v}" ] || { echo "Missing $v (check gcloud project and .env)"; exit 1; }
done
echo "Project $PROJECT_ID | bucket $BUCKET | image $IMAGE"

echo "== 1/7 Enabling APIs (first run takes a minute)"
gcloud services enable run.googleapis.com artifactregistry.googleapis.com \
  secretmanager.googleapis.com cloudscheduler.googleapis.com sqladmin.googleapis.com

echo "== 2/7 Artifact Registry repository"
gcloud artifacts repositories describe "$REPO" --location "$REGION" >/dev/null 2>&1 \
  || gcloud artifacts repositories create "$REPO" --repository-format docker --location "$REGION"

echo "== 3/7 Service account with least-privilege roles"
if ! gcloud iam service-accounts describe "$SA" >/dev/null 2>&1; then
  gcloud iam service-accounts create "$SA_NAME" --display-name "Daily ingestion runner"
  sleep 15  # new service accounts take a moment to become usable
fi
for role in roles/cloudsql.client roles/secretmanager.secretAccessor roles/run.invoker; do
  gcloud projects add-iam-policy-binding "$PROJECT_ID" --member "serviceAccount:$SA" \
    --role "$role" --condition None --quiet >/dev/null
done
gcloud storage buckets add-iam-policy-binding "gs://$BUCKET" --member "serviceAccount:$SA" \
  --role roles/storage.objectAdmin >/dev/null

echo "== 4/7 Secrets (API keys and DB password, from .env)"
for name in FINNHUB_API_KEY TIINGO_API_KEY DB_PASSWORD; do
  val=$(env_get "$name")
  [ -n "$val" ] || { echo "Missing $name in .env"; exit 1; }
  if gcloud secrets describe "$name" >/dev/null 2>&1; then
    printf %s "$val" | gcloud secrets versions add "$name" --data-file=- >/dev/null
  else
    printf %s "$val" | gcloud secrets create "$name" --data-file=- --replication-policy automatic >/dev/null
  fi
done

echo "== 5/7 Building and pushing the image (linux/amd64 for Cloud Run)"
gcloud auth configure-docker "$REGION-docker.pkg.dev" --quiet
docker buildx build --platform linux/amd64 -f Docker/Dockerfile.ingest -t "$IMAGE" --push .

echo "== 6/7 Cloud Run job"
gcloud run jobs deploy "$JOB" --image "$IMAGE" --region "$REGION" \
  --service-account "$SA" \
  --set-env-vars "GCS_BUCKET=$BUCKET,INSTANCE_CONNECTION_NAME=$INSTANCE_CONN,DB_USER=$DB_USER,DB_NAME=$DB_NAME,TRIGGERED_BY=scheduler" \
  --set-secrets "FINNHUB_API_KEY=FINNHUB_API_KEY:latest,TIINGO_API_KEY=TIINGO_API_KEY:latest,DB_PASSWORD=DB_PASSWORD:latest" \
  --max-retries 1 --task-timeout 30m

echo "== 7/7 Cloud Scheduler trigger ($SCHEDULE, America/New_York)"
URI="https://run.googleapis.com/v2/projects/$PROJECT_ID/locations/$REGION/jobs/$JOB:run"
if gcloud scheduler jobs describe "$JOB-schedule" --location "$REGION" >/dev/null 2>&1; then
  ACTION=update
else
  ACTION=create
fi
gcloud scheduler jobs "$ACTION" http "$JOB-schedule" --location "$REGION" \
  --schedule "$SCHEDULE" --time-zone "America/New_York" \
  --uri "$URI" --http-method POST --oauth-service-account-email "$SA"

echo
echo "Deployed. Test it now with:"
echo "  gcloud run jobs execute $JOB --region $REGION --wait"
