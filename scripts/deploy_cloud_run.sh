#!/usr/bin/env bash
set -euo pipefail

export PROJECT_ID="info520-data-comms-agent"
export REGION="us-central1"
export MODEL="gemini-3.5-flash-lite"

SA_MCP_EVENTS="sa-mcp-events@${PROJECT_ID}.iam.gserviceaccount.com"
SA_MCP_CAMPUS="sa-mcp-campus@${PROJECT_ID}.iam.gserviceaccount.com"
SA_AGENT_EVENTS="sa-agent-events@${PROJECT_ID}.iam.gserviceaccount.com"
SA_AGENT_SCHEDULE="sa-agent-schedule@${PROJECT_ID}.iam.gserviceaccount.com"
SA_AGENT_NAV="sa-agent-nav@${PROJECT_ID}.iam.gserviceaccount.com"
SA_COORDINATOR="sa-coordinator@${PROJECT_ID}.iam.gserviceaccount.com"

echo "=== TIER 1: Deploying Private MCP Servers ==="
gcloud run deploy mcp-vcu-events \
  --source=mcp_servers/vcu_events \
  --region="$REGION" \
  --no-allow-unauthenticated \
  --service-account="$SA_MCP_EVENTS" \
  --set-secrets="VCU_INTERNAL_SECRET=vcu-internal-secret:latest" \
  --memory=512Mi \
  --quiet

gcloud run deploy mcp-vcu-campus \
  --source=mcp_servers/vcu_campus \
  --region="$REGION" \
  --no-allow-unauthenticated \
  --service-account="$SA_MCP_CAMPUS" \
  --memory=512Mi \
  --quiet

MCP_EVENTS_URL=$(gcloud run services describe mcp-vcu-events --region="$REGION" --format="value(status.url)")
MCP_CAMPUS_URL=$(gcloud run services describe mcp-vcu-campus --region="$REGION" --format="value(status.url)")

echo "MCP Events URL: $MCP_EVENTS_URL"
echo "MCP Campus URL: $MCP_CAMPUS_URL"

echo "=== Binding least-privilege invoker IAM on MCP Servers ==="
gcloud run services add-iam-policy-binding mcp-vcu-events \
  --region="$REGION" \
  --member="serviceAccount:${SA_AGENT_EVENTS}" \
  --role="roles/run.invoker" >/dev/null

gcloud run services add-iam-policy-binding mcp-vcu-campus \
  --region="$REGION" \
  --member="serviceAccount:${SA_AGENT_SCHEDULE}" \
  --role="roles/run.invoker" >/dev/null

gcloud run services add-iam-policy-binding mcp-vcu-campus \
  --region="$REGION" \
  --member="serviceAccount:${SA_AGENT_NAV}" \
  --role="roles/run.invoker" >/dev/null

echo "=== TIER 2: Deploying 3 Private A2A Helper Agents ==="
gcloud run deploy vcucue-events-agent \
  --source=agents/events_agent \
  --region="$REGION" \
  --no-allow-unauthenticated \
  --service-account="$SA_AGENT_EVENTS" \
  --set-env-vars="GOOGLE_GENAI_USE_VERTEXAI=TRUE,GOOGLE_CLOUD_PROJECT=${PROJECT_ID},GOOGLE_CLOUD_LOCATION=global,GEMINI_MODEL=${MODEL},EVENTS_MCP_URL=${MCP_EVENTS_URL}/mcp" \
  --memory=1Gi \
  --quiet

gcloud run deploy vcucue-schedule-agent \
  --source=agents/schedule_agent \
  --region="$REGION" \
  --no-allow-unauthenticated \
  --service-account="$SA_AGENT_SCHEDULE" \
  --set-env-vars="GOOGLE_GENAI_USE_VERTEXAI=TRUE,GOOGLE_CLOUD_PROJECT=${PROJECT_ID},GOOGLE_CLOUD_LOCATION=global,GEMINI_MODEL=${MODEL},CAMPUS_MCP_URL=${MCP_CAMPUS_URL}/mcp" \
  --memory=1Gi \
  --quiet

gcloud run deploy vcucue-nav-agent \
  --source=agents/nav_agent \
  --region="$REGION" \
  --no-allow-unauthenticated \
  --service-account="$SA_AGENT_NAV" \
  --set-env-vars="GOOGLE_GENAI_USE_VERTEXAI=TRUE,GOOGLE_CLOUD_PROJECT=${PROJECT_ID},GOOGLE_CLOUD_LOCATION=global,GEMINI_MODEL=${MODEL},CAMPUS_MCP_URL=${MCP_CAMPUS_URL}/mcp" \
  --memory=1Gi \
  --quiet

EVENTS_AGENT_URL=$(gcloud run services describe vcucue-events-agent --region="$REGION" --format="value(status.url)")
SCHEDULE_AGENT_URL=$(gcloud run services describe vcucue-schedule-agent --region="$REGION" --format="value(status.url)")
NAV_AGENT_URL=$(gcloud run services describe vcucue-nav-agent --region="$REGION" --format="value(status.url)")

echo "=== Updating Helper Agent Cards to advertise real HTTPS Cloud Run URLs ==="
for pair in \
  "vcucue-events-agent|${EVENTS_AGENT_URL}" \
  "vcucue-schedule-agent|${SCHEDULE_AGENT_URL}" \
  "vcucue-nav-agent|${NAV_AGENT_URL}"; do
  svc="${pair%%|*}"
  url="${pair##*|}"
  host="${url#https://}"
  gcloud run services update "$svc" \
    --region="$REGION" \
    --update-env-vars="PUBLIC_HOST=${host},PUBLIC_PORT=443,PUBLIC_PROTOCOL=https" \
    --quiet >/dev/null
done

echo "=== Binding least-privilege invoker IAM on Helper Agents (Coordinator ONLY) ==="
for svc in vcucue-events-agent vcucue-schedule-agent vcucue-nav-agent; do
  gcloud run services add-iam-policy-binding "$svc" \
    --region="$REGION" \
    --member="serviceAccount:${SA_COORDINATOR}" \
    --role="roles/run.invoker" >/dev/null
done

echo "=== TIER 3: Deploying Public VCUCUE Coordinator + Chat UI ==="
gcloud run deploy vcucue-coordinator \
  --source=coordinator \
  --region="$REGION" \
  --allow-unauthenticated \
  --service-account="$SA_COORDINATOR" \
  --set-secrets="VCU_INTERNAL_SECRET=vcu-internal-secret:latest" \
  --set-env-vars="GOOGLE_GENAI_USE_VERTEXAI=TRUE,GOOGLE_CLOUD_PROJECT=${PROJECT_ID},GOOGLE_CLOUD_LOCATION=global,GEMINI_MODEL=${MODEL},EVENTS_AGENT_URL=${EVENTS_AGENT_URL},SCHEDULE_AGENT_URL=${SCHEDULE_AGENT_URL},NAV_AGENT_URL=${NAV_AGENT_URL}" \
  --memory=1Gi \
  --timeout=120 \
  --quiet

COORDINATOR_URL=$(gcloud run services describe vcucue-coordinator --region="$REGION" --format="value(status.url)")

cat << URLS > docs/cloud_run_urls.env
COORDINATOR_URL=${COORDINATOR_URL}
EVENTS_AGENT_URL=${EVENTS_AGENT_URL}
SCHEDULE_AGENT_URL=${SCHEDULE_AGENT_URL}
NAV_AGENT_URL=${NAV_AGENT_URL}
MCP_EVENTS_URL=${MCP_EVENTS_URL}
MCP_CAMPUS_URL=${MCP_CAMPUS_URL}
URLS

echo ""
echo "=============================================="
echo "ALL 6 CLOUD RUN SERVICES DEPLOYED SUCCESSFULLY"
echo "Public VCUCUE Chat App: ${COORDINATOR_URL}"
echo "Saved URLs to docs/cloud_run_urls.env"
echo "=============================================="
