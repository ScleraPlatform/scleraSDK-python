from .client_resource_catalog import ClientResourceCatalog


class ResourceHost:
    def __init__(self, actions=None, events=None, subdevices=None):
        self._catalog_obj = ClientResourceCatalog(
            actions=actions,
            events=events,
            subdevices=subdevices,
        )

    def _catalog(self):
        return self._catalog_obj

    def addAction(self, action):
        self._catalog_obj.addAction(action)
        return self

    def removeAction(self, action_or_id):
        self._catalog_obj.removeAction(action_or_id)
        return self

    def getAction(self, action_id):
        return self._catalog_obj.getAction(action_id)

    def getActions(self):
        return self._catalog_obj.getActionsArray()

    def addEvent(self, event):
        self._catalog_obj.addEvent(event)
        return self

    def removeEvent(self, event_or_id):
        self._catalog_obj.removeEvent(event_or_id)
        return self

    def getEvent(self, event_id):
        return self._catalog_obj.getEvent(event_id)

    def getEvents(self):
        return self._catalog_obj.getEventsArray()

    def addSubdevice(self, subdevice):
        self._catalog_obj.addSubdevice(subdevice)
        return self

    def removeSubdevice(self, subdevice_or_external_id):
        self._catalog_obj.removeSubdevice(subdevice_or_external_id)
        return self

    def getSubdevice(self, external_id):
        return self._catalog_obj.getSubdevice(external_id)

    def getSubdevices(self):
        return self._catalog_obj.getSubdevicesArray()
