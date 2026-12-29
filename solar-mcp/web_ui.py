import json
import os
import base64
import binascii
import hmac
from pathlib import Path

from azure.ai.projects import AIProjectClient
from azure.identity import AzureCliCredential, ManagedIdentityCredential
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

app = FastAPI(title="SolarSaathi Studio")
ROOT = Path(__file__).resolve().parent
PROJECT = os.environ["SOLAR_PROJECT_ENDPOINT"]
AGENT = "solar-weather-agent"

@app.middleware("http")
async def require_login(request: Request, call_next):
    if os.environ.get("SOLAR_REQUIRE_AUTH") == "1":
        password = os.environ.get("SOLAR_UI_PASSWORD", "")
        expected = ("solar:" + password).encode()
        supplied = b""
        scheme, _, value = request.headers.get("authorization", "").partition(" ")
        if scheme.lower() == "basic":
            try:
                supplied = base64.b64decode(value, validate=True)
            except (ValueError, binascii.Error):
                pass
        if not password or not hmac.compare_digest(supplied, expected):
            return JSONResponse(
                {"detail": "Sign in to SolarSaathi Studio."}, status_code=401,
                headers={"WWW-Authenticate": 'Basic realm="SolarSaathi Studio", charset="UTF-8"'},
            )
    return await call_next(request)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    previous_response_id: str | None = Field(default=None, max_length=200)


@app.get("/")
def home():
    return FileResponse(ROOT / "solar_ui.html")


@app.post("/api/chat")
def chat(request: ChatRequest):
    try:
        credential_type = ManagedIdentityCredential if os.environ.get("SOLAR_MANAGED_IDENTITY") == "1" else AzureCliCredential
        with credential_type() as credential:
            with AIProjectClient(endpoint=PROJECT, credential=credential, allow_preview=True) as project:
                with project.get_openai_client(agent_name=AGENT) as client:
                    options = {"input": request.message}
                    if request.previous_response_id:
                        options["previous_response_id"] = request.previous_response_id
                    response = client.responses.create(**options)
        cards = []
        for item in response.output:
            if item.type == "mcp_call" and item.output:
                try:
                    data = json.loads(item.output)
                    if isinstance(data, dict) and "city" in data:
                        cards.append(data)
                except (ValueError, TypeError):
                    pass
        if not response.output_text:
            raise HTTPException(status_code=502, detail="Agent did not return an answer. Please try again.")
        return {"answer": response.output_text, "response_id": response.id, "cards": cards}
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=502, detail="Could not reach the Foundry agent. Check Azure CLI sign-in and try again.")

