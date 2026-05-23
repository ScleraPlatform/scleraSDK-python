import asyncio
import json
from sclera import Device


async def main():
    client = Device(configPath="./demo.clientWsListener.json")

    client.on("connected", lambda: print("WS connected"))
    client.on("events/incoming", lambda data: print("Incoming event:", json.dumps(data, indent=2)))

    print("Connecting...")
    await client.connect()

    print("Subscribing to event...")
    sub = await client.subscribeToEvent(
        emitterId="EMITTER_CLIENT_ID",
        eventId="device.alert",
        handler=lambda payload: print("Listener handler:", json.dumps(payload, indent=2)),
    )
    print("Subscription result:", json.dumps(sub, indent=2))

    print("Waiting for events. Press Ctrl+C to exit.")
    try:
        while True:
            await asyncio.sleep(5)
    except KeyboardInterrupt:
        pass
    finally:
        await client.close()


if __name__ == "__main__":
    asyncio.run(main())
