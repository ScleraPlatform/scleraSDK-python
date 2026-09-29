import re
import secrets

from .action import Action
from .event import Event
from .collection import Collection
from .mutable_resource import MutableResource
from .color import normalize_optional_color
from .i18n import assert_valid_default_locale, assert_valid_translation, assert_within_limits

EXTERNAL_ID_RE = re.compile(r"^[a-zA-Z0-9._-]{1,128}$")


class Subdevice(MutableResource):
    def __init__(
        self,
        externalId=None,
        name=None,
        deviceType=None,
        color=None,
        connected=True,
        metadata=None,
        actions=None,
        events=None,
    ):
        super().__init__()
        self._external_id = None
        self._name = None
        self._device_type = deviceType
        self._color = None
        self._metadata = metadata
        self._connected = bool(connected) if connected is not None else True
        self._unauthorized = False
        self._unauthorized_message = None
        self._degraded = False
        self._degraded_message = None
        self._default_locale = None
        self._i18n = {}
        self._actions = {}
        self._events = {}
        self._collections = {}
        self._collection_listener_unsubs = {}
        self._host = None
        self._host_listener_unsub = None
        self._action_listener_unsubs = {}
        self._event_listener_unsubs = {}
        self._event_emitter_ids = {}

        if name:
            self._name = name
        if externalId:
            self.setExternalId(externalId, {"sync": False})
        if color is not None:
            self.setColor(color, {"sync": False})
        for action in actions or []:
            self.addAction(action, {"sync": False})
        for event in events or []:
            self.addEvent(event, {"sync": False})

    def _bind_host(self, host):
        self._host = host
        if self._host_listener_unsub:
            self._host_listener_unsub()
        self._host_listener_unsub = self.onChange(
            lambda opts: host.get("scheduleSubdeviceSync") and host["scheduleSubdeviceSync"](opts)
        )
        for action in self._actions.values():
            self._bind_action(action)
        for event in self._events.values():
            self._bind_event(event)
        for collection in self._collections.values():
            self._bind_collection(collection)
        return self

    def _unbind_host(self):
        for event in self._events.values():
            self._unbind_event(event)
        if self._host_listener_unsub:
            self._host_listener_unsub()
            self._host_listener_unsub = None
        self._host = None

    def _public_id(self):
        if not self._host:
            return None
        get_public_id = self._host.get("getPublicId")
        return get_public_id() if get_public_id else None

    @property
    def emitterId(self):
        public_id = self._public_id()
        if not public_id:
            raise RuntimeError(
                "Subdevice emitterId is not available until the hub is connected and the client id is known"
            )
        return public_id

    def _bind_action(self, action):
        if action in self._action_listener_unsubs:
            return
        self._action_listener_unsubs[action] = action.onChange(
            lambda opts: self._notify_change(opts)
        )

    def _unbind_action(self, action):
        unsub = self._action_listener_unsubs.pop(action, None)
        if unsub:
            unsub()

    def _bind_event(self, event):
        if event not in self._event_listener_unsubs:
            self._event_listener_unsubs[event] = event.onChange(
                lambda opts: self._notify_change(opts)
            )
        emitter_id = self._public_id()
        client = self._host.get("client") if self._host else None
        if emitter_id and client:
            event._register_emitter(client, {"emitterId": emitter_id})
            self._event_emitter_ids[event] = emitter_id

    def _unbind_event(self, event):
        unsub = self._event_listener_unsubs.pop(event, None)
        if unsub:
            unsub()
        emitter_id = self._event_emitter_ids.pop(event, None)
        if emitter_id is not None:
            event._unregister_emitter(emitter_id)

    def _refresh_event_bindings(self):
        client = self._host.get("client") if self._host else None
        new_id = self._public_id()
        for event in self._events.values():
            old_id = self._event_emitter_ids.pop(event, None)
            if old_id is not None:
                event._unregister_emitter(old_id)
            if new_id and client:
                event._register_emitter(client, {"emitterId": new_id})
                self._event_emitter_ids[event] = new_id

    def setExternalId(self, externalId, opts=None):
        if not isinstance(externalId, str) or not EXTERNAL_ID_RE.match(externalId):
            raise ValueError(
                "externalId must be 1–128 chars: letters, digits, dot, underscore, hyphen"
            )
        prev = self._external_id
        self._external_id = externalId
        if prev and prev != externalId and self._host:
            rekey = self._host.get("rekeySubdevice")
            if rekey:
                rekey(prev, self)
        self._refresh_event_bindings()
        self._notify_change(opts)
        return self

    def setName(self, name, opts=None):
        if not isinstance(name, str) or len(name) == 0:
            raise ValueError("Subdevice name must be a non-empty string")
        self._name = name
        self._notify_change(opts)
        return self

    def setDeviceType(self, deviceType, opts=None):
        self._device_type = deviceType
        self._notify_change(opts)
        return self

    def setColor(self, color, opts=None):
        self._color = normalize_optional_color(color)
        self._notify_change(opts)
        return self

    def setMetadata(self, metadata, opts=None):
        self._metadata = metadata
        self._notify_change(opts)
        return self

    def setDefaultLocale(self, locale, opts=None):
        """Locale that name/description base text is written in. Purely
        documentary; defaults to "en" server-side when omitted."""
        assert_valid_default_locale(locale, f'Subdevice "{self.externalId}"')
        self._default_locale = locale
        self._notify_change(opts)
        return self

    def setTranslations(self, translations, opts=None):
        """Replace the whole i18n annex (translations of this subdevice's
        own name/description — its actions/events carry their own annex)."""
        if not isinstance(translations, dict):
            raise ValueError(f'Subdevice "{self.externalId}": translations must be a dict keyed by locale')
        next_i18n = {}
        for locale, translation in translations.items():
            next_i18n[locale] = assert_valid_translation(
                locale,
                translation,
                allowed_groups=["name", "description"],
                label=f'Subdevice "{self.externalId}"',
            )
        assert_within_limits(next_i18n, f'Subdevice "{self.externalId}"')
        self._i18n = next_i18n
        self._notify_change(opts)
        return self

    def addTranslation(self, locale, translation, opts=None):
        """Add/replace a single locale's translation without touching the others."""
        merged = dict(self._i18n)
        merged[locale] = translation
        return self.setTranslations(merged, opts)

    @property
    def defaultLocale(self):
        return self._default_locale

    @property
    def i18n(self):
        return self._i18n

    def setConnected(self, connected, opts=None):
        self._connected = bool(connected)
        self._notify_change(opts)
        return self

    def setUnauthorized(self, value, opts=None):
        """Live-set the "unauthorized" status (e.g. expired/revoked credentials).
        Only meaningful while `connected` is True; the server hides status while
        disconnected regardless of this flag. If both unauthorized and degraded
        are set, unauthorized wins. `opts` may include `message` (a plain string
        or a `{locale: string}` map — see docs-drafts/i18n-catalogs.md) and `sync`."""
        opts = opts or {}
        self._unauthorized = bool(value)
        self._unauthorized_message = opts.get("message") if self._unauthorized else None
        self._notify_change(opts)
        return self

    def setDegraded(self, value, opts=None):
        """Live-set the "degraded" status (e.g. rate limited, partial
        functionality). Only meaningful while `connected` is True and while not
        unauthorized. `opts` may include `message` (a plain string or a
        `{locale: string}` map) and `sync`."""
        opts = opts or {}
        self._degraded = bool(value)
        self._degraded_message = opts.get("message") if self._degraded else None
        self._notify_change(opts)
        return self

    def addAction(self, action, opts=None):
        if not isinstance(action, Action):
            raise TypeError("action must be an Action instance")
        if not action.id:
            raise ValueError("Action must have an id before adding to Subdevice")
        self._actions[action.id] = action
        self._bind_action(action)
        self._notify_change(opts)
        return self

    def removeAction(self, action_or_id, opts=None):
        action_id = action_or_id if isinstance(action_or_id, str) else getattr(action_or_id, "id", None)
        action = self._actions.pop(action_id, None) if action_id else None
        if action:
            self._unbind_action(action)
        self._notify_change(opts)
        return self

    def addEvent(self, event, opts=None):
        if not isinstance(event, Event):
            raise TypeError("event must be an Event instance")
        if not event.id:
            raise ValueError("Event must have an id before adding to Subdevice")
        self._events[event.id] = event
        self._bind_event(event)
        self._notify_change(opts)
        return self

    def removeEvent(self, event_or_id, opts=None):
        event_id = event_or_id if isinstance(event_or_id, str) else getattr(event_or_id, "id", None)
        event = self._events.pop(event_id, None) if event_id else None
        if event:
            self._unbind_event(event)
        self._notify_change(opts)
        return self

    def _bind_collection(self, collection):
        if collection in self._collection_listener_unsubs:
            return
        self._collection_listener_unsubs[collection] = collection.onChange(
            lambda opts: self._notify_change(opts)
        )

    def _unbind_collection(self, collection):
        unsub = self._collection_listener_unsubs.pop(collection, None)
        if unsub:
            unsub()

    def addCollection(self, collection, opts=None):
        """Publish a catalog collection (plan v2.3 §1.3) so enum parameters
        on this subdevice's actions/events can reference it via `optionsFrom`."""
        if not isinstance(collection, Collection):
            raise TypeError("collection must be a Collection instance")
        self._collections[collection.id] = collection
        self._bind_collection(collection)
        self._notify_change(opts)
        return self

    def removeCollection(self, collection_or_id, opts=None):
        collection_id = (
            collection_or_id if isinstance(collection_or_id, str) else getattr(collection_or_id, "id", None)
        )
        collection = self._collections.pop(collection_id, None) if collection_id else None
        if collection:
            self._unbind_collection(collection)
        self._notify_change(opts)
        return self

    def getCollection(self, collection_id):
        return self._collections.get(collection_id)

    @property
    def collections(self):
        return dict(self._collections)

    def getAction(self, action_id):
        return self._actions.get(action_id)

    def getEvent(self, event_id):
        return self._events.get(event_id)

    @property
    def actions(self):
        return self.getActionsArray()

    @property
    def events(self):
        return self.getEventsArray()

    def getActionsArray(self):
        return list(self._actions.values())

    def getEventsArray(self):
        return list(self._events.values())

    @property
    def externalId(self):
        if not self._external_id:
            self._external_id = f"sc_{secrets.token_hex(6)}"
        return self._external_id

    @property
    def name(self):
        return self._name

    @property
    def deviceType(self):
        return self._device_type

    @property
    def metadata(self):
        return self._metadata

    @property
    def connected(self):
        return self._connected

    @property
    def unauthorized(self):
        return self._unauthorized

    @property
    def degraded(self):
        return self._degraded

    @property
    def statusValue(self):
        """"unauthorized" | "degraded" | None (unauthorized wins if both are set)."""
        if self._unauthorized:
            return "unauthorized"
        if self._degraded:
            return "degraded"
        return None

    @property
    def statusMessage(self):
        if self._unauthorized:
            return self._unauthorized_message
        if self._degraded:
            return self._degraded_message
        return None

    @property
    def status(self):
        """Computed 4-state status: "disconnected" | "unauthorized" | "degraded" | "connected"."""
        if not self._connected:
            return "disconnected"
        return self.statusValue or "connected"

    def toProposed(self):
        if not self._name:
            raise ValueError("Subdevice requires a name")
        result = {
            "externalId": self.externalId,
            "name": self._name,
        }
        if self._device_type:
            result["deviceType"] = self._device_type
        return result

    def export(self):
        if not self._name:
            raise ValueError("Subdevice requires a name")
        result = {
            "externalId": self.externalId,
            "name": self._name,
            "connected": self._connected,
        }
        status_value = self.statusValue
        if status_value is not None:
            result["status"] = status_value
            result["statusMessage"] = self.statusMessage
        if self._device_type:
            result["deviceType"] = self._device_type
        if self._color is not None:
            result["color"] = self._color
        if self._metadata is not None:
            result["metadata"] = self._metadata
        if self._default_locale is not None:
            result["defaultLocale"] = self._default_locale
        if self._i18n:
            result["i18n"] = self._i18n
        result["actions"] = [action.export() for action in self.getActionsArray()]
        result["events"] = [event.export() for event in self.getEventsArray()]
        if self._collections:
            result["collections"] = {
                collection_id: collection.export() for collection_id, collection in self._collections.items()
            }
        return result
