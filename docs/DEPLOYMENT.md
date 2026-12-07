# Deployment

## Local (Docker Compose)

```bash
cp .env.example .env        # set ANTHROPIC_API_KEY
docker compose up --build
```

- Dashboard: http://localhost:8080 (nginx serves the Angular build and proxies `/api`)
- API docs: http://localhost:8000/docs
- PostgreSQL 16 and Azurite (Azure Blob emulator) run as containers, so the stack uses
  the same storage code path as Azure.

## Azure

`infra/main.bicep` provisions:

| Resource | Purpose |
|---|---|
| Container Apps environment + Log Analytics | runs the API (internal ingress) and the dashboard (public ingress) |
| Azure Container Registry | images, pulled with a managed identity |
| Storage account, `documents` container | originals and page images; shared-key access disabled, the API uses its managed identity (Storage Blob Data Contributor) |
| PostgreSQL Flexible Server 16 (Burstable B1ms) | documents, extractions, fields, review audit trail |
| User-assigned managed identity | AcrPull + blob access |

```bash
az login
export ANTHROPIC_API_KEY=... POSTGRES_PASSWORD=...
./infra/deploy.sh my-docintel-rg westeurope docintel
```

The script deploys in two passes: the registry and data services first, then it builds
both images with `az acr build` and creates the Container Apps. It prints the dashboard URL.

Production notes:

- The Anthropic key and database URL are Container App secrets. Move them to Key Vault
  references if your organisation requires it.
- Postgres is reachable from Azure services via the `AllowAzureServices` firewall rule.
  For network isolation, put the environment and the server in a VNet with private access.
- Processing runs in the API process after upload, so the API keeps one warm replica.
  For high volume, move `app.worker.process_document` behind a queue (Azure Service Bus or
  Storage Queues) with a separate worker app.
- The schema is created at startup (`create_all`, serialised with an advisory lock).
  Introduce Alembic before the first schema change in production.

## CI

`.github/workflows/ci.yml` runs backend lint and tests (with Tesseract), the frontend
format check and production build, and `docker compose build`.
