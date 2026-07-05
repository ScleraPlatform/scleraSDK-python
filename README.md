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
