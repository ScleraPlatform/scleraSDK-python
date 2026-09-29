# sclera (Python SDK)

Python client SDK for Sclera devices, OAuth hub apps, actions, subdevices, and events.

```python
from sclera import Action, Device, Subdevice, App

action = Action("turn_on").setName("Turn on").setColor("#34D399")

light = Subdevice(
    externalId="light.kitchen",
    name="Kitchen light",
    deviceType="light",
    color="#F59E0B",
    actions=[action],
)

hub = Device(url="ws://localhost:3000/ws", color="#64748B", subdevices=[light])
await hub.connect()
await hub.login()  # syncs color via connection/setProfile

app = App(clientId="...", clientSecret="...", isHub=True, color="#64748B")
await app.registerSubdevices(subdevice_list)
```

## Device/subdevice status (4 states)

Every `Device`/`App` connection and every `Subdevice` has a computed 4-state
status: `disconnected` | `unauthorized` | `degraded` | `connected`.
`disconnected` is transport-level and always wins; `unauthorized` /
`degraded` are set live by your plugin and only shown while connected
(`unauthorized` wins if both are set).

```python
# On the subdevice itself
light.setUnauthorized(True, {"message": "Token expired, please re-link."})
light.unauthorized   # True
light.status         # "unauthorized"
light.setUnauthorized(False)  # clears it

light.setDegraded(True, {"message": "Rate limited, retrying."})
light.status          # "degraded"

# On the main connection (hub/device itself)
hub.setUnauthorized(True, {"message": "Hub credentials revoked."})
hub.status             # "unauthorized" (while hub.connected is True)
```

Both changes sync live to the server (debounced, like other catalog
changes) and propagate to the flow editor in real time. Backward compatible:
`connected` stays a plain boolean everywhere; `status`/`statusMessage` are
additive and omitted from `export()` until you actually set them.

`statusMessage` may also be a per-locale dict instead of a plain string —
see the i18n section below.

## i18n (multi-language catalogs)

`Action`, `Event` and `Subdevice` all export an optional `i18n` annex
alongside their base `name`/`description`/parameter/output/enum text, so
someone editing flows in Spanish sees Spanish labels even though your code
is written with English base text. Full wire format and the editor's
fallback chain: `docs-drafts/i18n-catalogs.md` in the server repo.

```python
action.setDefaultLocale("en")  # optional; documents what locale name/description/... are written in
action.setTranslations({
    "es": {
        "name": "Cambiar escena",
        "description": "Cambia a una escena guardada de OBS",
        "parameters": {"sceneId": {"name": "Escena"}},
        "outputs": {"ok": {"name": "Resultado"}},
        "enumValues": {"sceneId": {"intro": "Intro", "brb": "Ausente"}},
    },
})
action.addTranslation("pt-BR", {"name": "Trocar cena"})  # merges into the existing i18n, doesn't replace it
```

Same methods (`setTranslations`/`addTranslation`/`setDefaultLocale`) exist
on `Event` (translation groups: `name`, `description`, `payload`,
`parameters`, `enumValues`) and `Subdevice` (translation groups: `name`,
`description` only — a subdevice's actions/events carry their own `i18n`).
Every id referenced under `parameters`/`outputs`/`payload`/`enumValues` is
validated against the resource's actual parameters/outputs at call time —
translating a parameter id that doesn't exist raises `ValueError`
immediately.

`statusMessage` accepts a per-locale dict anywhere it accepts a string:

```python
subdevice.setUnauthorized(True, {
    "message": {"en": "Token expired", "es": "Token caducado"},
})
```

The connection itself (`ScleraClient`, `App`) only gets
`setDefaultLocale(locale)` — there's no `i18n` annex to set on the profile,
just the locale that its own `statusMessage` base text is written in.

Backward compatible: `i18n`/`defaultLocale` are both optional and omitted
from `export()` until set; a resource with neither present validates and
renders exactly as before this feature.

## outputSchema (JSON Schema draft-07)

`EventPayloadVariable` and `ActionOutput` accept an optional JSON Schema via `setOutputSchema()`. The flow editor uses it to expand object keys. The SDK validates values **before** they leave the client.

- If `outputSchema` is set, that schema is the source of truth (`jsonschema` Draft 7). The declared `type` is not used for that field.
- If `outputSchema` is omitted, the SDK only checks the declared `type` (`string` | `number` | `boolean` | `object` | `array`).
- Missing keys in the payload/result are allowed. Extra keys are allowed unless the schema sets `additionalProperties: False`.
- A failed check raises; the event is not emitted and the action result is not returned.

`setType()` on payload fields and outputs only accepts `string` | `number` | `boolean` | `object` | `array`. Action parameters also accept `enum`.

## Action parameter enums

`ActionParameter.setType("enum")` plus `setEnumValues()` renders a dropdown in the flow editor (no input pin by default). Values may be primitives or `EnumValue({ "key", "value" })` pairs.

```python
from sclera import ActionParameter, EnumValue

ActionParameter("op").setName("Op").setType("enum").setEnumValues([
    EnumValue({"key": "Equals", "value": "=="}),
    "!=",
])

ActionParameter("mode").setName("Mode").setType("enum").setEnumValues(
    ["auto", "manual"]
).setShowAsSocket(True)
```

```python
from sclera import (
    Action,
    ActionOutput,
    ActionParameter,
    Event,
    EventPayloadVariable,
)

order_schema = {
    "type": "object",
    "required": ["id", "total"],
    "properties": {
        "id": {"type": "string", "minLength": 1},
        "total": {"type": "number", "minimum": 0},
        "customer": {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "email": {"type": "string", "format": "email"},
            },
        },
    },
}

order_placed = (
    Event("order_placed")
    .setName("Order Placed")
    .addPayloadVariable(
        EventPayloadVariable("order")
        .setName("Order")
        .setType("object")
        .setOutputSchema(order_schema)
    )
)

get_order = (
    Action("get_order")
    .setName("Get Order")
    .addParameter(
        ActionParameter("id").setName("Id").setType("string").setRequired(True)
    )
    .addOutput(
        ActionOutput("order")
        .setName("Order")
        .setType("object")
        .setOutputSchema(order_schema)
    )
    .setExec(lambda params, _caller=None, _context=None: {
        "id": params["id"],
        "total": 12.5,
        "customer": {"name": "Ada"},
    })
)

# Event.emit validates payload fields that are present.
await order_placed.emit({
    "order": {"id": "ord_1", "total": 12.5, "customer": {"name": "Ada"}},
})

# Action.exec validates each output that is present on the result.
```

You can also pass `outputSchema` in the constructor options dict:

```python
ActionOutput({
    "id": "order",
    "name": "Order",
    "type": "object",
    "outputSchema": order_schema,
})
```
