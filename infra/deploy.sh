#!/usr/bin/env bash
set -euo pipefail

: "${GCP_PROJECT_ID:?Missing GCP_PROJECT_ID}"
: "${REGION:=us-central1}"
: "${ARTIFACT_REGISTRY_REPOSITORY:?Missing ARTIFACT_REGISTRY_REPOSITORY}"
: "${IMAGE_NAME:=api-distancia-entregas}"
: "${JOB_NAME:=api-distancia-entregas-job}"
: "${CLOUD_RUN_SERVICE_ACCOUNT_EMAIL:?Missing CLOUD_RUN_SERVICE_ACCOUNT_EMAIL}"
: "${GOOGLE_MAPS_API_KEY_SECRET:?Missing GOOGLE_MAPS_API_KEY_SECRET}"

SOURCE_ORDERS_TABLE="${SOURCE_ORDERS_TABLE:-pulse-462923.dados_pos.Orders}"
DESTINATION_TABLE="${DESTINATION_TABLE:-pulse-462923.analytics.entregas_enriquecidas}"
ROUTE_CACHE_TABLE="${ROUTE_CACHE_TABLE:-pulse-462923.analytics.route_cache}"
STORE_LOCATIONS_TABLE="${STORE_LOCATIONS_TABLE:-pulse-462923.analytics.store_locations}"
IMAGE_URI="${REGION}-docker.pkg.dev/${GCP_PROJECT_ID}/${ARTIFACT_REGISTRY_REPOSITORY}/${IMAGE_NAME}:$(git rev-parse --short HEAD)"

docker build -t "${IMAGE_URI}" .
docker push "${IMAGE_URI}"

gcloud run jobs deploy "${JOB_NAME}" \
  --project="${GCP_PROJECT_ID}" \
  --region="${REGION}" \
  --image="${IMAGE_URI}" \
  --service-account="${CLOUD_RUN_SERVICE_ACCOUNT_EMAIL}" \
  --set-env-vars="GCP_PROJECT_ID=${GCP_PROJECT_ID},SOURCE_ORDERS_TABLE=${SOURCE_ORDERS_TABLE},DESTINATION_TABLE=${DESTINATION_TABLE},ROUTE_CACHE_TABLE=${ROUTE_CACHE_TABLE},STORE_LOCATIONS_TABLE=${STORE_LOCATIONS_TABLE},GOOGLE_MAPS_API_KEY_SECRET=${GOOGLE_MAPS_API_KEY_SECRET}" \
  --max-retries=1 \
  --tasks=1 \
  --task-timeout=3600s \
  --memory=1Gi \
  --cpu=1

echo "Job deployed: ${JOB_NAME}"
