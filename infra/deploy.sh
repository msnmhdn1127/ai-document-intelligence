#!/usr/bin/env bash
# Deploy to Azure in two passes: (1) registry + data services, (2) build images in the
# registry and create the Container Apps.
#
#   az login
#   export ANTHROPIC_API_KEY=... POSTGRES_PASSWORD=...
#   ./infra/deploy.sh <resource-group> [location] [prefix]
set -euo pipefail

RG=${1:?resource group}
LOCATION=${2:-westeurope}
PREFIX=${3:-docintel}
TAG=$(git rev-parse --short HEAD 2>/dev/null || date +%s)
: "${ANTHROPIC_API_KEY:?set ANTHROPIC_API_KEY}"
: "${POSTGRES_PASSWORD:?set POSTGRES_PASSWORD}"
ROOT=$(cd "$(dirname "$0")/.." && pwd)

deploy() {
  az deployment group create -g "$RG" -n "docintel-$1-$TAG" \
    --template-file "$ROOT/infra/main.bicep" \
    --parameters prefix="$PREFIX" location="$LOCATION" deployApps="$2" \
      backendImage="${3:-}" frontendImage="${4:-}" \
      anthropicApiKey="$ANTHROPIC_API_KEY" postgresPassword="$POSTGRES_PASSWORD" \
    --query properties.outputs -o json
}

az group create -n "$RG" -l "$LOCATION" -o none
OUT=$(deploy base false)
ACR=$(echo "$OUT" | python3 -c 'import json,sys;print(json.load(sys.stdin)["acrName"]["value"])')
LOGIN=$(echo "$OUT" | python3 -c 'import json,sys;print(json.load(sys.stdin)["acrLoginServer"]["value"])')

az acr build -r "$ACR" -t "docintel-api:$TAG" "$ROOT/backend"
az acr build -r "$ACR" -t "docintel-web:$TAG" "$ROOT/frontend"

deploy apps true "$LOGIN/docintel-api:$TAG" "$LOGIN/docintel-web:$TAG"
