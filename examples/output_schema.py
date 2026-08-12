"""
Declaring JSON Schema (draft-07) on event payload fields and action outputs.
Register these on a Device with registerEvents / registerActions, then emit/exec as usual.
Invalid values raise locally and are not sent.
"""

from sclera import (
    Action,
    ActionOutput,
    ActionParameter,
    Event,
    EventPayloadVariable,
)

order_schema = {
    "type": "object",
    "additionalProperties": True,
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
    .setAutoAccept(True)
    .addPayloadVariable(
        EventPayloadVariable("order")
        .setName("Order")
        .setType("object")
        .setOutputSchema(order_schema)
    )
    .addPayloadVariable(
        EventPayloadVariable("note")
        .setName("Note")
        .setType("string")
        .setOutputSchema({"type": "string", "minLength": 1})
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
    .setExec(
        lambda params, _caller=None, _context=None: {
            "id": params["id"],
            "total": 12.5,
            "customer": {"name": "Ada", "email": "ada@example.com"},
        }
    )
)
