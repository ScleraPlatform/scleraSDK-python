from .event_payload_variable import EventPayloadVariable


class Event:
    def __init__(self):
        self._id = None
        self._name = None
        self._description = None
        self._autoAccept = True
        self._payload_variables: list[EventPayloadVariable] = []
        self._client = None

    def setId(self, id: str):
        if not isinstance(id, str) or len(id) == 0:
            raise ValueError("Event id must be a non-empty string")
        self._id = id
        return self

    def setName(self, name: str):
        if not isinstance(name, str) or len(name) == 0:
            raise ValueError("Event name must be a non-empty string")
        self._name = name
        return self

    def setDescription(self, description: str):
        if not isinstance(description, str):
            raise ValueError("Event description must be a string")
        self._description = description
        return self

    def setAutoAccept(self, autoAccept: bool):
        if not isinstance(autoAccept, bool):
            raise ValueError("Event autoAccept must be a boolean")
        self._autoAccept = autoAccept
        return self

    def setPayloadVariables(self, variables: list[EventPayloadVariable]):
        if not isinstance(variables, list) or not all(isinstance(v, EventPayloadVariable) for v in variables):
            raise TypeError("payload variables must be a list of EventPayloadVariable instances")
        self._payload_variables = variables
        return self

    def addPayloadVariable(self, variable: EventPayloadVariable):
        if not isinstance(variable, EventPayloadVariable):
            raise TypeError("variable must be an EventPayloadVariable instance")
        self._payload_variables.append(variable)
        return self

    @property
    def id(self):
        return self._id

    def _bindClient(self, client):
        self._client = client
        return self

    async def emit(self, payload: dict, targetListenerIds: list[str] = None, targetUserIds: list[str] = None):
        if not self._client:
            raise RuntimeError(f'Event "{self._id}" is not registered. Call registerEvents() first.')
        return await self._client.emitEvent(self._id, payload, targetListenerIds, targetUserIds)

    def export(self) -> dict:
        if not self._id:
            raise ValueError("Event requires an id")
        if not self._name:
            raise ValueError("Event requires a name")

        obj = {
            "id": self._id,
            "name": self._name,
            "autoAccept": self._autoAccept,
        }

        if self._description is not None:
            obj["description"] = self._description

        if self._payload_variables:
            obj["payloadSchema"] = {
                "type": "object",
                "properties": {v.id: v.export() for v in self._payload_variables},
            }

        return obj
