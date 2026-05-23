import asyncio
import json
from sclera import Device, Event, EventPayloadVariable


def build_events():
    alert = (
        Event()
        .setId("device.alert")
        .setName("Device Alert")
        .setDescription("Emitted when a device crosses a threshold")
        .addPayloadVariable(
            EventPayloadVariable()
            .setId("level")
            .setName("Level")
            .setType("string")
            .setRequired(True)
        )
        .addPayloadVariable(
            EventPayloadVariable()
            .setId("message")
            .setName("Message")
            .setType("string")
            .setRequired(True)
        )
    )
    return [alert]


async def main():
    client = Device(configPath="./demo.clientWsEvents.json")

    client.on("connected", lambda: print("WS connected"))
    client.on("events/incoming", lambda data: print("Incoming event:", json.dumps(data, indent=2)))

    print("Connecting...")
    await client.connect()

    print("Registering events...")
    await client.registerEvents(build_events())

    print("Emitting sample alert...")
    await client.emitEvent("device.alert", {"level": "warning", "message": "CPU > 85%"})

    print("Done. Keep running to receive events.")
    try:
        while True:
            await asyncio.sleep(5)
    except KeyboardInterrupt:
        pass
    finally:
        await client.close()


if __name__ == "__main__":
    asyncio.run(main())
