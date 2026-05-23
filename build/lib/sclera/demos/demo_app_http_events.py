import asyncio
import json
from sclera import App, Event, EventPayloadVariable, Action, ActionParameter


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


async def main():
    app = App(
        clientId="YOUR_CLIENT_ID",
        clientSecret="YOUR_CLIENT_SECRET",
        webhookSigningSecret="YOUR_WEBHOOK_SIGNING_SECRET",
    )

    app.on("events/subRequest", lambda data: print("Sub request:", json.dumps(data, indent=2)))
    app.on("events/incoming", lambda data: print("Incoming event:", json.dumps(data, indent=2)))

    actions = build_actions()
    events = build_events()

    print("Registering actions...")
    await app.registerActions(actions)

    print("Registering events...")
    await app.registerEvents(events)

    print("Emitting sample event...")
    await app.emitEvent("sensor.temperature", {"sensorId": "sensor-1", "celsius": 22.5})

    print("Done. Keep your webhook endpoint running to receive events.")


if __name__ == "__main__":
    asyncio.run(main())
