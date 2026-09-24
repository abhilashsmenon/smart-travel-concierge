"""Minimal FastAPI proxy for a deployed A2A agent (Agent Runtime, agents-cli 1.1.0+).

The browser talks ONLY to this proxy (same origin, no CORS, no GCP creds in the
browser). The proxy authenticates with Application Default Credentials and
forwards chat to the deployed agent over the A2A protocol, returning replies as
structured parts the chat UI knows how to show:

  * {"kind": "text", "text": ...}  -> a normal chat bubble
  * {"kind": "a2ui", "data": ...}  -> one A2UI message (beginRendering /
    surfaceUpdate); static/index.html renders these as a card.
"""

import json
import os
import uuid

import google.auth
import google.auth.transport.requests
import httpx
from a2a.client import ClientConfig, ClientFactory
from a2a.types import (
    AgentCard,
    Message,
    Part,
    Role,
    SendMessageRequest,
    TaskArtifactUpdateEvent,
)
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from google.protobuf.json_format import ParseDict

RESOURCE = os.environ["AGENT_ENGINE_RESOURCE_NAME"]
# The agent's app directory (matches agent_directory in agents-cli-manifest.yaml).
AGENT_DIRECTORY = os.environ.get("AGENT_DIRECTORY", "app")
# Location is embedded in the resource name: projects/<p>/locations/<loc>/reasoningEngines/<id>.
LOCATION = RESOURCE.split("/locations/")[1].split("/")[0]

# A2A endpoint for an Agent Runtime deployment, via the Agent Engine HTTP
# passthrough.
A2A_BASE = (
    f"https://{LOCATION}-aiplatform.googleapis.com/reasoningEngines/v1/"
    f"{RESOURCE}/api/a2a/{AGENT_DIRECTORY}"
)
A2A_CARD_URL = f"{A2A_BASE}/.well-known/agent-card.json"

# The agent tags its A2UI data parts with this mime type.
_A2UI_MIME = "application/json+a2ui"

# One set of ADC credentials, refreshed per request (access tokens expire ~1h).
_creds, _ = google.auth.default(
    scopes=["https://www.googleapis.com/auth/cloud-platform"]
)


def _auth_headers() -> dict[str, str]:
    _creds.refresh(google.auth.transport.requests.Request())
    return {
        "Authorization": f"Bearer {_creds.token}",
        "Content-Type": "application/json",
    }


app = FastAPI()


@app.exception_handler(Exception)
async def _json_errors(request: Request, exc: Exception):
    return JSONResponse(
        status_code=200,
        content={
            "parts": [{"kind": "text", "text": f"Error: {type(exc).__name__}: {exc}"}]
        },
    )


# Reuse ONE A2A context per user so the agent remembers the conversation.
_contexts: dict[str, str] = {}
_card: AgentCard | None = None


async def _get_card(client: httpx.AsyncClient) -> AgentCard:
    global _card
    if _card is None:
        resp = await client.get(A2A_CARD_URL)
        resp.raise_for_status()
        raw = resp.json()
        if not hasattr(AgentCard, "DESCRIPTOR"):
            card_dict = {
                "name": raw.get("name") or "agent",
                "description": raw.get("description") or "",
                "version": raw.get("version") or "1.0",
                "url": A2A_BASE,
                "capabilities": raw.get("capabilities") or {},
                "default_input_modes": raw.get("defaultInputModes")
                or raw.get("default_input_modes")
                or ["text"],
                "default_output_modes": raw.get("defaultOutputModes")
                or raw.get("default_output_modes")
                or ["text"],
                "skills": raw.get("skills") or [],
                "supported_interfaces": raw.get("supportedInterfaces")
                or raw.get("supported_interfaces")
                or [],
            }
            if hasattr(AgentCard, "model_validate"):
                card = AgentCard.model_validate(card_dict)
            else:
                card = AgentCard(**card_dict)
        else:
            card = ParseDict(raw, AgentCard(), ignore_unknown_fields=True)
            if getattr(card, "supported_interfaces", None):
                card.supported_interfaces[0].url = A2A_BASE
        _card = card
    return _card


def _user_role():
    if not hasattr(Role, "DESCRIPTOR"):
        return "user"
    return getattr(Role, "ROLE_USER", 1)


def _create_send_message_request(message_text: str, context_id: str | None):
    msg_id = str(uuid.uuid4())
    role = _user_role()
    msg = Message(
        message_id=msg_id,
        role=role,
        parts=[Part(text=message_text)],
        context_id=context_id,
    )
    if not hasattr(SendMessageRequest, "DESCRIPTOR"):
        return msg
    return SendMessageRequest(message=msg)


def _extract_parts(parts: list) -> list[dict]:
    """Turn A2A response parts into structured parts for the chat UI."""
    out: list[dict] = []
    for p in parts:
        root = getattr(p, "root", p)
        text = getattr(root, "text", None)
        if text:
            out.append({"kind": "text", "text": text})

        data = getattr(root, "data", None)
        if data:
            meta = getattr(root, "metadata", None) or {}
            mime = meta.get("mimeType") if isinstance(meta, dict) else None
            if mime == _A2UI_MIME:
                if isinstance(data, (bytes, bytearray)):
                    try:
                        data = json.loads(data.decode("utf-8"))
                    except Exception:
                        pass
                elif isinstance(data, str):
                    try:
                        data = json.loads(data)
                    except Exception:
                        pass
                out.append({"kind": "a2ui", "data": data})

        url = getattr(root, "url", None)
        if url and not text:
            out.append({"kind": "text", "text": url})

    return out


@app.post("/chat")
async def chat(req: Request):
    body = await req.json()
    message = body.get("message", "")
    user_id = body.get("user_id") or "web-user"
    parts: list[dict] = []

    async with httpx.AsyncClient(headers=_auth_headers(), timeout=120) as client:
        card = await _get_card(client)
        factory = ClientFactory(ClientConfig(httpx_client=client))
        a2a_client = factory.create(card)

        req_obj = _create_send_message_request(message, _contexts.get(user_id))

        async for event in a2a_client.send_message(req_obj):
            if isinstance(event, tuple):
                task, update = event
                if task is not None and getattr(task, "context_id", None):
                    _contexts[user_id] = task.context_id
                if isinstance(update, TaskArtifactUpdateEvent):
                    parts.extend(_extract_parts(update.artifact.parts))
            else:
                payload = (
                    event.WhichOneof("payload") if hasattr(event, "WhichOneof") else None
                )
                if payload == "artifact_update":
                    parts.extend(_extract_parts(event.artifact_update.artifact.parts))
                elif payload == "status_update":
                    su = event.status_update
                    if getattr(su, "context_id", None):
                        _contexts[user_id] = su.context_id
                    if su.status.HasField("message"):
                        parts.extend(_extract_parts(su.status.message.parts))

    if not parts:
        parts = [{"kind": "text", "text": "(The agent didn't return a reply.)"}]
    return JSONResponse({"parts": parts})


# Serve the chat UI (keep this mount last so /chat wins).
app.mount("/", StaticFiles(directory="static", html=True), name="static")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", 8080)))
