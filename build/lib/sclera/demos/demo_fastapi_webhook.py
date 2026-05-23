import json
from fastapi import FastAPI, Request
from sclera import App, Action, ActionParameter, Event, EventPayloadVariable

app = FastAPI()

sclera_app = App(
    clientId="YOUR_CLIENT_ID",
    clientSecret="YOUR_CLIENT_SECRET",
    webhookSigningSecret="YOUR_WEBHOOK_SIGNING_SECRET",
)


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


@app.on_event("startup")
async def register_sclera():
    await sclera_app.registerActions(build_actions())
    await sclera_app.registerEvents(build_events())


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


@app.post("/emit-demo")
async def emit_demo():
    return await sclera_app.emitEvent("audit.login", {"userId": "u-123", "ip": "127.0.0.1"})
