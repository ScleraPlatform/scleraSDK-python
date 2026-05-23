import html
import json
import secrets
from contextlib import asynccontextmanager
from urllib.parse import urlencode

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sclera import App, Event, EventPayloadVariable, Action, ActionParameter

SCLERA_URL = "https://apisclera.darye.dev"
CLIENT_ID = "a3ec8211f1ddea107d01ff542f637d48c360035c1d569b199b42cc08807bacbe"
CLIENT_SECRET = "scs_64162605f47dd8aefd5061e7ee2150cbbe0a5d72e64a9c93ab2789234818f414"
WEBHOOK_SIGNING_SECRET = "whsec_99a875254801fc3a827627b45ac4ea51179ecc760cf35e44931b951b95f6e572"
REDIRECT_URI = "http://localhost:8001/callback"
SCOPE = "profile email"

SESSION_COOKIE = "sclera_session"
_state_cache = set()
_sessions = {}


def build_events():
    temperature = (
        Event()
        .setId("sensor.temperature")
        .setName("Temperature Updated")
        .setDescription("Emitted when a sensor updates its temperature")
        .addPayloadVariable(
            EventPayloadVariable()
            .setId("sensorId")
            .setName("Sensor ID")
            .setType("string")
            .setRequired(True)
        )
        .addPayloadVariable(
            EventPayloadVariable()
            .setId("celsius")
            .setName("Celsius")
            .setType("number")
            .setRequired(True)
        )
    )
    return [temperature]


def build_actions():
    set_threshold = (
        Action()
        .setId("sensor.setThreshold")
        .setName("Set Temperature Threshold")
        .setDescription("Update a sensor threshold and return the new value")
        .addParameter(
            ActionParameter()
            .setId("sensorId")
            .setName("Sensor ID")
            .setType("string")
            .setRequired(True)
        )
        .addParameter(
            ActionParameter()
            .setId("threshold")
            .setName("Threshold")
            .setType("number")
            .setRequired(True)
        )
        .setOutput({"type": "object"})
        .setExec(lambda params, caller=None: {
            "sensorId": params.get("sensorId"),
            "threshold": params.get("threshold"),
            "updatedBy": caller,
        })
    )
    return [set_threshold]


sclera_app = App(
    clientId=CLIENT_ID,
    clientSecret=CLIENT_SECRET,
    scleraUrl=SCLERA_URL,
    webhookSigningSecret=WEBHOOK_SIGNING_SECRET,
)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    await sclera_app.registerActions(build_actions())
    await sclera_app.registerEvents(build_events())
    yield


app = FastAPI(lifespan=lifespan)


def _get_session(request: Request):
    session_id = request.cookies.get(SESSION_COOKIE)
    if not session_id:
        return None
    return _sessions.get(session_id)


@app.get("/")
async def home(request: Request):
    session = _get_session(request)
    if not session:
        return HTMLResponse(
            "<!DOCTYPE html>"
            "<html><head><meta charset=\"utf-8\"><title>Login</title></head>"
            "<body>"
            "<h1>Sclera HTTP Events Demo</h1>"
            "<p>You are not signed in.</p>"
            "<p><a href=\"/login\">Sign in with Sclera</a></p>"
            "</body></html>",
        )

    user = session.get("user", {})
    safe_name = html.escape(str(user.get("name", "-")))
    safe_email = html.escape(str(user.get("email", "-")))
    safe_user_json = html.escape(json.dumps(user, indent=2))
    return HTMLResponse(
        "<!DOCTYPE html>"
        "<html><head><meta charset=\"utf-8\"><title>Emit Event</title></head>"
        "<body>"
        "<h1>Sclera HTTP Events Demo</h1>"
        f"<p>Signed in as <strong>{safe_name}</strong> ({safe_email})</p>"
        "<h2>User info</h2>"
        f"<pre>{safe_user_json}</pre>"
        "<form method=\"post\" action=\"/emit\">"
        "<button type=\"submit\">Emit sensor.temperature</button>"
        "</form>"
        "<p><a href=\"/logout\">Sign out</a></p>"
        "</body></html>",
    )


@app.get("/login")
async def login():
    state = secrets.token_urlsafe(16)
    _state_cache.add(state)
    params = {
        "response_type": "code",
        "client_id": CLIENT_ID,
        "redirect_uri": REDIRECT_URI,
        "scope": SCOPE,
        "state": state,
    }
    return RedirectResponse(f"{SCLERA_URL}/oauth/authorize?{urlencode(params)}")


@app.get("/callback")
async def callback(request: Request):
    code = request.query_params.get("code")
    error = request.query_params.get("error")
    state = request.query_params.get("state")

    if error:
        safe_error = html.escape(error)
        return HTMLResponse(
            "<!DOCTYPE html>"
            "<html><head><meta charset=\"utf-8\"><title>Error</title></head>"
            "<body>"
            "<h1>Authorization failed</h1>"
            f"<p><code>{safe_error}</code></p>"
            "<p><a href=\"/\">Back</a></p>"
            "</body></html>",
            status_code=400,
        )

    if not code:
        return HTMLResponse("<h1>Missing code</h1><p><a href='/'>Back</a></p>", status_code=400)

    if not state or state not in _state_cache:
        return HTMLResponse("<h1>Invalid state</h1><p><a href='/'>Back</a></p>", status_code=400)
    _state_cache.discard(state)

    async with httpx.AsyncClient() as client:
        token_res = await client.post(
            f"{SCLERA_URL}/oauth/token",
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": REDIRECT_URI,
                "client_id": CLIENT_ID,
                "client_secret": CLIENT_SECRET,
            },
        )

    if token_res.status_code >= 400:
        try:
            err = token_res.json()
        except Exception:
            err = {"error": token_res.text}
        return HTMLResponse(
            "<!DOCTYPE html>"
            "<html><head><meta charset=\"utf-8\"><title>Token Error</title></head>"
            "<body>"
            "<h1>Token exchange failed</h1>"
            f"<pre>{html.escape(json.dumps(err, indent=2))}</pre>"
            "<p><a href=\"/\">Back</a></p>"
            "</body></html>",
            status_code=400,
        )

    tokens = token_res.json()
    access_token = tokens.get("access_token")
    if not access_token:
        return HTMLResponse("<h1>Missing access token</h1><p><a href='/'>Back</a></p>", status_code=400)

    async with httpx.AsyncClient() as client:
        user_res = await client.get(
            f"{SCLERA_URL}/oauth/userinfo",
            headers={"Authorization": f"Bearer {access_token}"},
        )

    if user_res.status_code >= 400:
        return HTMLResponse(
            "<!DOCTYPE html>"
            "<html><head><meta charset=\"utf-8\"><title>Error</title></head>"
            "<body>"
            "<h1>Failed to fetch user info</h1>"
            "<p><a href=\"/\">Back</a></p>"
            "</body></html>",
            status_code=400,
        )

    user = user_res.json()
    session_id = secrets.token_urlsafe(16)
    _sessions[session_id] = {"tokens": tokens, "user": user}
    response = RedirectResponse("/")
    response.set_cookie(SESSION_COOKIE, session_id, httponly=True)
    return response


@app.get("/logout")
async def logout(request: Request):
    session_id = request.cookies.get(SESSION_COOKIE)
    if session_id:
        _sessions.pop(session_id, None)
    response = RedirectResponse("/")
    response.delete_cookie(SESSION_COOKIE)
    return response


@app.post("/emit")
async def emit_event(request: Request):
    session = _get_session(request)
    if not session:
        return RedirectResponse("/login")

    result = await sclera_app.emitEvent(
        "sensor.temperature",
        {"sensorId": "sensor-1", "celsius": 22.5},
    )

    return HTMLResponse(
        "<!DOCTYPE html>"
        "<html><head><meta charset=\"utf-8\"><title>Event Sent</title></head>"
        "<body>"
        "<h1>Event emitted</h1>"
        f"<pre>{html.escape(json.dumps(result, indent=2))}</pre>"
        "<p><a href=\"/\">Back</a></p>"
        "</body></html>",
    )


@app.post("/webhook")
async def sclera_webhook(request: Request):
    raw = await request.body()
    body = json.loads(raw)
    return await sclera_app.handle_webhook(
        body,
        raw_body=raw,
        headers=dict(request.headers),
    )
