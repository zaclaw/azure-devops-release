# Azure DevOps Releases → Port

Catalog Azure DevOps **releases** and **release environments** into [Port](https://getport.io) by sending each release (with its environments) to a Port webhook for processing.

## Requirements

- Python 3.8+
- Azure DevOps organization with Release pipelines
- Port account with a webhook action (or API usage) to receive the payloads

## Environment variables

| Variable | Required | Description |
|----------|----------|-------------|
| `ADO_PAT` | Yes | Azure DevOps Personal Access Token (needs Release read scope) |
| `ADO_ORG` | Yes | Azure DevOps organization name (e.g. `my-org`) |
| `PORT_CLIENT_ID` | Yes | Port API client ID (for webhook auth if needed) |
| `PORT_CLIENT_SECRET` | Yes | Port API client secret |
| `PORT_WEBHOOK_URL` | No* | URL to POST each release payload. If unset, script only lists releases and does not send. |
| `PORT_TOP` | No | Max releases per project (default `100`) |

\* Set `PORT_WEBHOOK_URL` to the URL of a Port **Action** configured as a **Webhook** so Port can process each payload (e.g. create/update entities, run logic).

## Setup

1. Create a virtualenv and install dependencies:

   ```bash
   cd /Users/zac/Code/scripts/azure-devops-releases
   python3 -m venv .venv
   source .venv/bin/activate  # or .venv\Scripts\activate on Windows
   pip install -r requirements.txt
   ```

2. In Azure DevOps, create a PAT with **Release (Read)** (and **Project and team (Read)** for listing projects).

3. In Port, create a Webhook action that will receive the payloads. Use the action’s webhook URL as `PORT_WEBHOOK_URL`.

4. Export the env vars (or use a `.env` file and load it before running):

   ```bash
   export ADO_ORG="your-org"
   export ADO_PAT="your-ado-pat"
   export PORT_CLIENT_ID="your-port-client-id"
   export PORT_CLIENT_SECRET="your-port-client-secret"
   export PORT_WEBHOOK_URL="https://api.getport.io/v1/actions/your-action-id/runs?token=..."
   ```

## Run

```bash
python main.py
```

The script will:

1. List all projects in `ADO_ORG`.
2. For each project, call the Azure DevOps **Release** API (`vsrm.dev.azure.com`) with `$expand=environments`.
3. For each release, build a JSON payload containing project, release, and environments.
4. POST each payload to `PORT_WEBHOOK_URL` with `Authorization: Bearer <Port token>` when Port credentials are set.

Payload shape (summary): `project`, `release` (id, name, status, dates, definition, artifacts), `environments` (id, name, status, deploy steps, etc.).

## Payload shape (for Port mapping)

Each webhook request body looks like:

```json
{
  "project": { "id": "...", "name": "..." },
  "release": {
    "id": 123,
    "name": "Release-1",
    "status": "active",
    "createdOn": "...",
    "modifiedOn": "...",
    "releaseDefinition": { "id": 1, "name": "My Pipeline" },
    "artifacts": [ ... ]
  },
  "environments": [
    {
      "id": 456,
      "name": "Dev",
      "status": "succeeded",
      "definitionEnvironmentId": 1,
      "deploySteps": [ ... ]
    }
  ]
}
```

Use this in your Port webhook action to create/update blueprints (e.g. `azure_devops_release`, `azure_devops_release_environment`) and relations as needed.
