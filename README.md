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
