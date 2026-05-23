import asyncio
import json
from sclera import Device


async def main():
    client = Device(configPath="./demo.clientWsListener.json")

    client.on("connected", lambda: print("WS connected"))
    client.on("disconnected", lambda: print("WS disconnected"))
    # client.on("message", lambda msg: print("WS message:", json.dumps(msg, indent=2)))
    client.on(
        "pairingStarted",
        lambda data: print(
            "Pairing code:",
            data.get("userCode"),
            "(expiresIn:",
            data.get("expiresIn"),
            ")",
        ),
    )
    client.on("paired", lambda data: print("Paired:", json.dumps(data, indent=2)))

    print("Connecting...")
    await client.connect()

    while True:
        try:
            await client.login()
            print("Login successful!")
            break
        except Exception as e:
            print("Failed to login:", e)
            print("Pairing device... Follow the code printed above.")
            paired = await client.pair(
                deviceName="Python Demo Listener Device",
                deviceType="desktop",
                requestedPermissions=["actions:exec", "events:listen"],
            )
            print("Pairing complete:", json.dumps(paired, indent=2))
    
    client.on("events/incoming", lambda data: print("Incoming event:", json.dumps(data, indent=2)))

    print("Subscribing to event...")
    sub = await client.subscribeToEvent(
        emitterId="782087eb-8f1e-429a-9286-9f53bea0d3fe",
        eventId="sensor.temperature",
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
