import asyncio
import json
from sclera import Device, Action, ActionParameter


def build_actions():
    ping = (
        Action()
        .setId("device.ping")
        .setName("Ping")
        .setDescription("Return a simple pong with metadata")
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


async def main():
    client = Device(configPath="./demo.clientWsPairing.json")

    client.on("connected", lambda: print("WS connected"))
    client.on("disconnected", lambda: print("WS disconnected"))
    client.on("message", lambda msg: print("WS message:", json.dumps(msg, indent=2)))

    print("Connecting...")
    await client.connect()

    print("Registering actions...")
    client.registerActions(build_actions())

    print("Pairing device...")
    paired = await client.pair(
        deviceName="Python Demo Device",
        deviceType="desktop",
        requestedPermissions=["actions:exec", "events:listen"],
    )
    print("Pairing complete:", json.dumps(paired, indent=2))

    print("Waiting for server requests. Press Ctrl+C to exit.")
    try:
        while True:
            await asyncio.sleep(5)
    except KeyboardInterrupt:
        pass
    finally:
        await client.close()


if __name__ == "__main__":
    asyncio.run(main())
