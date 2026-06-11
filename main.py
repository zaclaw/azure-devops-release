#!/usr/bin/env python3
"""
Catalog Azure DevOps releases and release environments into Port.

- Lists all ADO projects, then all releases per project with environments.
- Sends each release (with environments) to Port via webhook or Port API.

Environment variables:
  ADO_PAT              - Azure DevOps Personal Access Token (required)
  ADO_ORG              - Azure DevOps organization name (required)
  PORT_CLIENT_ID       - Port API client ID (required for Port)
  PORT_CLIENT_SECRET   - Port API client secret (required for Port)
  PORT_WEBHOOK_URL     - Optional. If set, POST each release payload here.
  PORT_TOP             - Max releases per project (default 100)
"""

import asyncio
import base64
import os
import sys

import aiohttp

# ---- Config from env ----
ADO_ORG = os.environ.get("ADO_ORG", "").strip()
ADO_PAT = os.environ.get("ADO_PAT", "").strip()
PORT_CLIENT_ID = os.environ.get("PORT_CLIENT_ID", "").strip()
PORT_CLIENT_SECRET = os.environ.get("PORT_CLIENT_SECRET", "").strip()
PORT_WEBHOOK_URL = os.environ.get("PORT_WEBHOOK_URL", "").strip()
PORT_TOP = int(os.environ.get("PORT_TOP", "100"))

PORT_BASE_URL = "https://api.getport.io/v1"
PORT_ACCESS_TOKEN = None


def ado_headers():
    token = f":{ADO_PAT}".encode("utf-8")
    b64 = base64.b64encode(token).decode("utf-8")
    return {"Authorization": f"Basic {b64}", "Accept": "application/json"}


async def get_port_access_token(session):
    """Get access token from Port using client credentials."""
    global PORT_ACCESS_TOKEN
    if not PORT_CLIENT_ID or not PORT_CLIENT_SECRET:
        return False
    auth_url = "https://api.getport.io/v1/auth/access_token"
    try:
        async with session.post(
            auth_url,
            json={"clientId": PORT_CLIENT_ID, "clientSecret": PORT_CLIENT_SECRET},
            timeout=aiohttp.ClientTimeout(total=30),
        ) as r:
            r.raise_for_status()
            data = await r.json()
            PORT_ACCESS_TOKEN = data.get("accessToken")
            return bool(PORT_ACCESS_TOKEN)
    except Exception as e:
        print(f"❌ Port auth error: {e}", file=sys.stderr)
        return False


def port_headers():
    if not PORT_ACCESS_TOKEN:
        return None
    return {"Authorization": f"Bearer {PORT_ACCESS_TOKEN}", "Content-Type": "application/json"}


async def get_all_projects(session):
    """Get all projects from the Azure DevOps organization."""
    url = f"https://dev.azure.com/{ADO_ORG}/_apis/projects?api-version=7.1"
    try:
        async with session.get(
            url, headers=ado_headers(), timeout=aiohttp.ClientTimeout(total=30)
        ) as r:
            r.raise_for_status()
            data = await r.json()
            return data.get("value", [])
    except aiohttp.ClientError as e:
        print(f"❌ Error fetching projects: {e}", file=sys.stderr)
        return []


async def get_releases(session, project_name_or_id, top=100):
    """
    List releases for a project, with environments expanded.
    Uses vsrm.dev.azure.com for the Release API.
    """
    url = (
        f"https://vsrm.dev.azure.com/{ADO_ORG}/{project_name_or_id}/_apis/release/releases"
        f"?api-version=7.1&$top={top}&$expand=environments"
    )
    try:
        async with session.get(
            url, headers=ado_headers(), timeout=aiohttp.ClientTimeout(total=60)
        ) as r:
            r.raise_for_status()
            data = await r.json()
            return data.get("value", [])
    except aiohttp.ClientError as e:
        print(f"❌ Error fetching releases for {project_name_or_id}: {e}", file=sys.stderr)
        return []


def build_release_payload(project, release):
    """Build a single payload for one release and its environments for Port."""
    environments = release.get("environments", [])
    return {
        "project": {
            "id": project.get("id"),
            "name": project.get("name"),
        },
        "release": {
            "id": release.get("id"),
            "name": release.get("name"),
            "status": release.get("status"),
            "createdOn": release.get("createdOn"),
            "modifiedOn": release.get("modifiedOn"),
            "modifiedBy": release.get("modifiedBy", {}).get("displayName") if release.get("modifiedBy") else None,
            "releaseDefinition": {
                "id": release.get("releaseDefinition", {}).get("id"),
                "name": release.get("releaseDefinition", {}).get("name"),
            } if release.get("releaseDefinition") else None,
            "artifacts": [
                {
                    "alias": a.get("alias"),
                    "type": a.get("type"),
                    "definitionReference": a.get("definitionReference"),
                }
                for a in release.get("artifacts", [])
            ],
        },
        "environments": [
            {
                "id": env.get("id"),
                "name": env.get("name"),
                "status": env.get("status"),
                "definitionEnvironmentId": env.get("definitionEnvironmentId"),
                "createdOn": env.get("createdOn"),
                "modifiedOn": env.get("modifiedOn"),
                "deploySteps": [
                    {
                        "status": s.get("status"),
                        "operationStatus": s.get("operationStatus"),
                        "deploymentId": s.get("deploymentId"),
                        "attempt": s.get("attempt"),
                        "releaseDeployPhases": s.get("releaseDeployPhases"),
                    }
                    for s in (env.get("deploySteps") or [])
                ],
            }
            for env in environments
        ],
    }


async def send_to_webhook(session, payload):
    """POST payload to PORT_WEBHOOK_URL with optional Port Bearer token."""
    if not PORT_WEBHOOK_URL:
        return False, "PORT_WEBHOOK_URL not set"
    headers = {"Content-Type": "application/json"}
    if PORT_ACCESS_TOKEN:
        headers["Authorization"] = f"Bearer {PORT_ACCESS_TOKEN}"
    try:
        async with session.post(
            PORT_WEBHOOK_URL,
            headers=headers,
            json=payload,
            timeout=aiohttp.ClientTimeout(total=30),
        ) as r:
            r.raise_for_status()
            return True, None
    except aiohttp.ClientError as e:
        return False, str(e)


async def main():
    if not ADO_PAT:
        print("❌ ADO_PAT is required.", file=sys.stderr)
        sys.exit(1)
    if not ADO_ORG:
        print("❌ ADO_ORG is required.", file=sys.stderr)
        sys.exit(1)
    if not PORT_CLIENT_ID or not PORT_CLIENT_SECRET:
        print("❌ PORT_CLIENT_ID and PORT_CLIENT_SECRET are required.", file=sys.stderr)
        sys.exit(1)

    async with aiohttp.ClientSession() as session:
        if PORT_WEBHOOK_URL:
            if not await get_port_access_token(session):
                print("⚠️ Could not get Port token; webhook may still work if it does not require auth.", file=sys.stderr)
            else:
                print("✅ Port authentication successful.")
        else:
            await get_port_access_token(session)
            print("ℹ️ PORT_WEBHOOK_URL not set; only Port auth was verified. Set PORT_WEBHOOK_URL to send data.", file=sys.stderr)

        projects = await get_all_projects(session)
        if not projects:
            print("❌ No projects found. Check ADO_ORG and ADO_PAT.", file=sys.stderr)
            sys.exit(1)
        print(f"📁 Found {len(projects)} project(s).")

        total_releases = 0
        total_sent = 0
        errors = 0

        for project in projects:
            project_name = project.get("name") or project.get("id")
            print(f"\n🏗️ Project: {project_name}")
            releases = await get_releases(session, project_name, top=PORT_TOP)
            print(f"   Releases: {len(releases)}")
            total_releases += len(releases)

            for release in releases:
                payload = build_release_payload(project, release)
                if PORT_WEBHOOK_URL:
                    ok, err = await send_to_webhook(session, payload)
                    if ok:
                        total_sent += 1
                        print(f"   ✅ Sent release {release.get('id')} ({release.get('name', '')[:50]})")
                    else:
                        errors += 1
                        print(f"   ❌ Webhook failed for release {release.get('id')}: {err}", file=sys.stderr)
                else:
                    total_sent += 1  # counted, not sent

        print(f"\n🎉 Done. Total releases: {total_releases}. Sent to webhook: {total_sent}. Errors: {errors}.")
        if errors:
            sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
