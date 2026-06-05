def _resolve_id(ref):
    if isinstance(ref, str):
        return ref
    if ref and isinstance(ref, dict):
        return ref.get("id") or ref.get("externalId")
    if ref is not None:
        return getattr(ref, "id", None) or getattr(ref, "externalId", None)
    return None


class ClientResourceCatalog:
    def __init__(self, actions=None, events=None, subdevices=None):
        self._actions = {}
        self._events = {}
        self._subdevices = {}
        for action in actions or []:
            self.addAction(action)
        for event in events or []:
            self.addEvent(event)
        for subdevice in subdevices or []:
            self.addSubdevice(subdevice)

    def addAction(self, action):
        from .action import Action

        if not isinstance(action, Action):
            raise TypeError("action must be an Action instance")
        if not action.id:
            raise ValueError("Action must have an id")
        self._actions[action.id] = action
        return action

    def removeAction(self, action_or_id):
        action_id = _resolve_id(action_or_id)
        if action_id:
            self._actions.pop(action_id, None)
        return self

    def getAction(self, action_id):
        return self._actions.get(action_id)

    def getActionsArray(self):
        return list(self._actions.values())

    def addEvent(self, event):
        from .event import Event

        if not isinstance(event, Event):
            raise TypeError("event must be an Event instance")
        if not event.id:
            raise ValueError("Event must have an id")
        self._events[event.id] = event
        return event

    def removeEvent(self, event_or_id):
        event_id = _resolve_id(event_or_id)
        if event_id:
            self._events.pop(event_id, None)
        return self

    def getEvent(self, event_id):
        return self._events.get(event_id)

    def getEventsArray(self):
        return list(self._events.values())

    def addSubdevice(self, subdevice):
        from .subdevice import Subdevice

        if not isinstance(subdevice, Subdevice):
            raise TypeError("subdevice must be a Subdevice instance")
        if not subdevice.name:
            raise ValueError("Subdevice must have a name")
        self._subdevices[subdevice.externalId] = subdevice
        return subdevice

    def removeSubdevice(self, subdevice_or_external_id):
        if isinstance(subdevice_or_external_id, str):
            key = subdevice_or_external_id
        else:
            key = getattr(subdevice_or_external_id, "externalId", None)
        if key:
            self._subdevices.pop(key, None)
        return self

    def rekeySubdevice(self, old_external_id, subdevice):
        if old_external_id:
            self._subdevices.pop(old_external_id, None)
        self._subdevices[subdevice.externalId] = subdevice
        return self

    def getSubdevice(self, external_id):
        return self._subdevices.get(external_id)

    def getSubdevicesArray(self):
        return list(self._subdevices.values())

    def applySubdeviceActions(self, target_map):
        target_map.clear()
        for subdevice in self._subdevices.values():
            action_map = {}
            for action in subdevice.getActionsArray():
                action_map[action.id] = action
            target_map[subdevice.externalId] = action_map
