#!/usr/bin/env bash
set -euo pipefail

export PROJECT_ID="info520-data-comms-agent"
export REGION="us-central1"

gcloud config set project "$PROJECT_ID" --quiet

echo "=== 1. Creating Secret Manager secret (vcu-internal-secret) ==="
if ! gcloud secrets describe vcu-internal-secret >/dev/null 2>&1; then
  printf "vcucue-demo-secret-2026" | gcloud secrets create vcu-internal-secret \
    --replication-policy="automatic" \
    --data-file=-
else
  echo "Secret vcu-internal-secret already exists."
fi

echo "=== 2. Creating 6 dedicated least-privilege Service Accounts ==="
create_sa() {
  local sa_id="$1"
  local display="$2"
  if ! gcloud iam service-accounts describe "${sa_id}@${PROJECT_ID}.iam.gserviceaccount.com" >/dev/null 2>&1; then
    gcloud iam service-accounts create "$sa_id" --display-name="$display"
  else
    echo "Service account $sa_id already exists."
  fi
}

create_sa "sa-mcp-events"     "VCUCUE MCP Events Server SA"
create_sa "sa-mcp-campus"     "VCUCUE MCP Campus Server SA"
create_sa "sa-agent-events"   "VCUCUE Events A2A Agent SA"
create_sa "sa-agent-schedule" "VCUCUE Schedule A2A Agent SA"
create_sa "sa-agent-nav"      "VCUCUE Nav A2A Agent SA"
create_sa "sa-coordinator"    "VCUCUE Coordinator Agent SA"

sleep 10
echo "=== 3. Granting least-privilege project & secret roles ==="
grant_proj_role() {
  local sa_email="$1"
  local role="$2"
  gcloud projects add-iam-policy-binding "$PROJECT_ID" \
    --member="serviceAccount:${sa_email}" \
    --role="$role" \
    --condition=None >/dev/null
}

# Logging + Trace for all 6 services
for sa in sa-mcp-events sa-mcp-campus sa-agent-events sa-agent-schedule sa-agent-nav sa-coordinator; do
  email="${sa}@${PROJECT_ID}.iam.gserviceaccount.com"
  grant_proj_role "$email" "roles/logging.logWriter"
  grant_proj_role "$email" "roles/cloudtrace.agent"
done

# Vertex AI access ONLY for the 4 LLM agents (NOT the MCP servers)
for sa in sa-agent-events sa-agent-schedule sa-agent-nav sa-coordinator; do
  email="${sa}@${PROJECT_ID}.iam.gserviceaccount.com"
  grant_proj_role "$email" "roles/aiplatform.user"
done

# Secret Manager access ONLY for mcp-vcu-events and coordinator
for sa in sa-mcp-events sa-coordinator; do
  email="${sa}@${PROJECT_ID}.iam.gserviceaccount.com"
  gcloud secrets add-iam-policy-binding vcu-internal-secret \
    --member="serviceAccount:${email}" \
    --role="roles/secretmanager.secretAccessor" >/dev/null
done

echo "=== IAM & Secret Manager setup complete ==="
