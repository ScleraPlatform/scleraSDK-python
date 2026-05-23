import html
import json
import secrets
from urllib.parse import urlencode
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sclera import App, Action, ActionParameter, Event, EventPayloadVariable

SCLERA_URL = "https://apisclera.darye.dev"
CLIENT_ID = "0d6878c8f8357a10f43c573b92aa34f55f0fe92ba76047bc1daf47004744e480"
CLIENT_SECRET = "scs_76140ce75f21a1bc9d7d2982544fdc745f24ed2f3d23d835d0e330545926db2f"
WEBHOOK_SIGNING_SECRET = "whsec_624d05daaa4709d9316bc7f7f3e879238a7460eb2561ac8348320c3c8a338bda"
REDIRECT_URI = "http://localhost:8000/callback"
SCOPE = "profile email"

EMITTER_ID = ""
LISTEN_EVENT_ID = "device.alert"

_state_cache = set()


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

    print("App setup complete. EmitterID: ", sclera_app._clientId)

    if (EMITTER_ID and LISTEN_EVENT_ID):
        print(f"Subscribing to {EMITTER_ID}:{LISTEN_EVENT_ID}...")
        await sclera_app.subscribeToEvent(
            emitterId=EMITTER_ID,
            eventId=LISTEN_EVENT_ID,
            handler=lambda payload: print("Event payload:", json.dumps(payload, indent=2)),
        )
    yield


app = FastAPI(lifespan=lifespan)


def build_actions():
    ping = (
        Action()
        .setId("fastapi.ping")
        .setName("Ping")
        .setDescription("Returns a pong and caller info")
        .addParameter(
            ActionParameter()
            .setId("message")
            .setName("Message")
            .setType("string")
            .setRequired(False)
            .setDefaultValue("hello")
        )
        .setOutput({"type": "object"})
        .setExec(lambda params, caller=None: {
            "pong": True,
            "message": params.get("message"),
            "caller": caller,
        })
    )
    return [ping]


def build_events():
    audit = (
        Event()
        .setId("audit.login")
        .setName("Login Audit")
        .setDescription("Emitted on successful login")
        .addPayloadVariable(
            EventPayloadVariable()
            .setId("userId")
            .setName("User ID")
            .setType("string")
            .setRequired(True)
        )
        .addPayloadVariable(
            EventPayloadVariable()
            .setId("ip")
            .setName("IP")
            .setType("string")
            .setRequired(True)
        )
    )
    return [audit]


@app.post("/webhook")
async def sclera_webhook(request: Request):
    raw = await request.body()
    body = json.loads(raw)
    result = await sclera_app.handle_webhook(
        body,
        raw_body=raw,
        headers=dict(request.headers),
    )
    return result


@app.get("/emit-demo")
async def emit_demo():
    return await sclera_app.emitEvent("audit.login", {"userId": "u-123", "ip": "127.0.0.1"})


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
            "<p><a href=\"/login\">Try again</a></p>"
            "</body></html>",
            status_code=400,
        )

    if not code:
        return HTMLResponse(
            "<h1>Missing code</h1><p><a href='/login'>Go back</a></p>",
            status_code=400,
        )

    if not state or state not in _state_cache:
        return HTMLResponse(
            "<h1>Invalid state</h1><p><a href='/login'>Try again</a></p>",
            status_code=400,
        )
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
            "<p><a href=\"/login\">Try again</a></p>"
            "</body></html>",
            status_code=400,
        )

    tokens = token_res.json()
    access_token = tokens.get("access_token")
    if not access_token:
        return HTMLResponse(
            "<h1>Missing access token</h1><p><a href='/login'>Try again</a></p>",
            status_code=400,
        )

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
            "<p><a href=\"/login\">Try again</a></p>"
            "</body></html>",
            status_code=400,
        )

    user = user_res.json()
    safe_sub = html.escape(str(user.get("sub", "-")))
    safe_name = html.escape(str(user.get("name", "-")))
    safe_email = html.escape(str(user.get("email", "-")))
    picture = user.get("picture")
    if picture:
        picture_html = f"<img src=\"{html.escape(picture)}\" alt=\"avatar\" width=\"48\">"
    else:
        picture_html = "-"

    return HTMLResponse(
        "<!DOCTYPE html>"
        "<html><head><meta charset=\"utf-8\"><title>Welcome</title></head>"
        "<body>"
        "<h1>Signed in with Sclera</h1>"
        "<table border=\"1\" cellpadding=\"6\">"
        f"<tr><th>sub</th><td>{safe_sub}</td></tr>"
        f"<tr><th>name</th><td>{safe_name}</td></tr>"
        f"<tr><th>email</th><td>{safe_email}</td></tr>"
        f"<tr><th>picture</th><td>{picture_html}</td></tr>"
        "</table>"
        "<p><a href=\"/login\">Sign out and try again</a></p>"
        "</body></html>",
        status_code=200,
    )
