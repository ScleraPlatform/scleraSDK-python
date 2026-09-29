import asyncio
import base64
import hashlib
import json
import os
import secrets
import uuid
import weakref

import websockets
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from .resource_host import ResourceHost
from .subdevice import Subdevice
from .subdevice_id import build_subdevice_public_id
from .sync_options import normalize_register_opts
from .color import normalize_optional_color
from .event_parameter_match import match_event_parameters
from .i18n import assert_valid_default_locale

SYNC_DEBOUNCE_MS = 50


class ScleraClient(ResourceHost):
    def __init__(
        self,
        url="wss://apisclera.darye.dev/ws",
        configPath="./sclera-client.json",
        color=None,
        actions=None,
        events=None,
        subdevices=None,
    ):
        super().__init__(actions=actions, events=events, subdevices=subdevices)
        self._url = url
        self._ws = None
        self._pending = {}
        self._config = {}
        self._configPath = configPath
        self._color = None
        self._unauthorized = False
        self._unauthorized_message = None
        self._degraded = False
        self._degraded_message = None
        self._default_locale = None
        self._event_handlers = {}
        self._listen_task = None

        self._ecdh_private = None
        self._emitter_channel_keys = {}
        self._channel_keys = {}
        self._event_callbacks = {}
        self._listener_params = {}  # "emitterId:eventId" → {listenerClientId: parameters}
        self._session_active = False
        self._hub_client_id = None
        self._sync_timers = {}
        self._subdevice_actions = {}
        self._catalog_action_unsubs = weakref.WeakKeyDictionary()
        self._catalog_event_unsubs = weakref.WeakKeyDictionary()

        if configPath:
            self._loadConfig()
        if color is not None:
            self.setColor(color)
        self._bind_all_catalog_resources()

    def setColor(self, color):
        self._color = normalize_optional_color(color)
        self.scheduleConnectionProfileSync()
        return self

    def scheduleConnectionProfileSync(self, opts=None):
        self._schedule_resource_sync("connectionProfile", opts)

    def setDefaultLocale(self, locale):
        """Locale that this connection's statusMessage base text is written
        in. Purely documentary; defaults to "en" server-side when omitted."""
        assert_valid_default_locale(locale, "Connection")
        self._default_locale = locale
        self.scheduleConnectionProfileSync()
        return self

    @property
    def defaultLocale(self):
        return self._default_locale

    def setUnauthorized(self, value, opts=None):
        """Live-set the "unauthorized" status for this connection itself (as
        opposed to one of its subdevices). Only meaningful while connected; the
        server hides status while disconnected regardless of this flag. If both
        unauthorized and degraded are set, unauthorized wins. `opts` may include
        `message` (a plain string or a `{locale: string}` map) and `sync`."""
        opts = opts or {}
        self._unauthorized = bool(value)
        self._unauthorized_message = opts.get("message") if self._unauthorized else None
        self.scheduleConnectionStatusSync(opts)
        return self

    def setDegraded(self, value, opts=None):
        """Live-set the "degraded" status for this connection itself."""
        opts = opts or {}
        self._degraded = bool(value)
        self._degraded_message = opts.get("message") if self._degraded else None
        self.scheduleConnectionStatusSync(opts)
        return self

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
        if not self.connected:
            return "disconnected"
        return self.statusValue or "connected"

    @property
    def connected(self):
        """Live transport connectivity (True once the WS session is active)."""
        return bool(self._session_active and self._ws)

    def scheduleConnectionStatusSync(self, opts=None):
        self._schedule_resource_sync("connectionStatus", opts)

    def addAction(self, action, opts=None):
        super().addAction(action)
        self._bind_catalog_action(action)
        self.scheduleActionSync(opts)
        return self

    def removeAction(self, action_or_id, opts=None):
        action_id = action_or_id if isinstance(action_or_id, str) else getattr(action_or_id, "id", None)
        action = self.getAction(action_id) if action_id else None
        super().removeAction(action_or_id)
        if action:
            self._unbind_catalog_action(action)
        self.scheduleActionSync(opts)
        return self

    def addEvent(self, event, opts=None):
        super().addEvent(event)
        self._bind_catalog_event(event)
        self.scheduleEventSync(opts)
        return self

    def removeEvent(self, event_or_id, opts=None):
        event_id = event_or_id if isinstance(event_or_id, str) else getattr(event_or_id, "id", None)
        event = self.getEvent(event_id) if event_id else None
        super().removeEvent(event_or_id)
        if event:
            self._unbind_catalog_event(event)
        self.scheduleEventSync(opts)
        return self

    def addSubdevice(self, subdevice, opts=None):
        super().addSubdevice(subdevice)
        self._bind_subdevice(subdevice)
        self.scheduleSubdeviceSync(opts)
        return self

    def removeSubdevice(self, subdevice_or_external_id, opts=None):
        key = (
            subdevice_or_external_id
            if isinstance(subdevice_or_external_id, str)
            else getattr(subdevice_or_external_id, "externalId", None)
        )
        subdevice = self.getSubdevice(key) if key else None
        if subdevice:
            subdevice._unbind_host()
        super().removeSubdevice(subdevice_or_external_id)
        self.scheduleSubdeviceSync(opts)
        return self

    def _bind_catalog_action(self, action):
        if action in self._catalog_action_unsubs:
            return
        self._catalog_action_unsubs[action] = action.onChange(
            lambda opts: self.scheduleActionSync(opts)
        )

    def _unbind_catalog_action(self, action):
        unsub = self._catalog_action_unsubs.pop(action, None)
        if unsub:
            unsub()

    def _bind_catalog_event(self, event):
        if event in self._catalog_event_unsubs:
            return
        self._catalog_event_unsubs[event] = event.onChange(
            lambda opts: self.scheduleEventSync(opts)
        )

    def _unbind_catalog_event(self, event):
        unsub = self._catalog_event_unsubs.pop(event, None)
        if unsub:
            unsub()

    def _bind_subdevice(self, subdevice):
        subdevice._bind_host(
            {
                "client": self,
                "scheduleSubdeviceSync": lambda o: self.scheduleSubdeviceSync(o),
                "rekeySubdevice": lambda old_key, sd: self._catalog().rekeySubdevice(old_key, sd),
                "getPublicId": lambda: (
                    build_subdevice_public_id(parent_id, subdevice.externalId)
                    if (parent_id := (self._hub_client_id or self._config.get("deviceId")))
                    else None
                ),
            }
        )
        subdevice._refresh_event_bindings()

    def _emitter_channel_key(self, emitter_id, event_id):
        resolved = self._normalize_emitter_key(emitter_id)
        return f"{resolved}:{event_id}" if resolved else event_id

    async def _ensure_hub_client_id(self):
        if self._hub_client_id:
            return self._hub_client_id
        user = await self.getUser()
        self._hub_client_id = (user or {}).get("clientId") or self._config.get("deviceId")
        return self._hub_client_id

    def _prepare_subdevice_event_keys(self, subdevices):
        parent_id = self._hub_client_id
        if not parent_id:
            return
        for subdevice in subdevices:
            emitter_id = build_subdevice_public_id(parent_id, subdevice.externalId)
            for event in subdevice.getEventsArray():
                key = self._emitter_channel_key(emitter_id, event.id)
                if key not in self._emitter_channel_keys:
                    self._emitter_channel_keys[key] = secrets.token_bytes(32)

    def rekeySubdevice(self, old_external_id, subdevice):
        self._catalog().rekeySubdevice(old_external_id, subdevice)

    def _bind_all_catalog_resources(self):
        for action in self.getActions():
            self._bind_catalog_action(action)
        for event in self.getEvents():
            self._bind_catalog_event(event)
        for subdevice in self.getSubdevices():
            self._bind_subdevice(subdevice)

    def scheduleActionSync(self, opts=None):
        self._schedule_resource_sync("actions", opts)

    def scheduleEventSync(self, opts=None):
        self._schedule_resource_sync("events", opts)

    def scheduleSubdeviceSync(self, opts=None):
        self._schedule_resource_sync("subdevices", opts)

    def _schedule_resource_sync(self, resource, opts=None):
        sync_opts = normalize_register_opts(opts)
        if not sync_opts["sync"] or not self._session_active or not self._ws:
            return

        pending = self._sync_timers.get(resource)
        if pending:
            pending["task"].cancel()
            pending["replace"] = pending["replace"] or sync_opts["replace"]
        else:
            pending = {"replace": sync_opts["replace"]}
            self._sync_timers[resource] = pending

        async def flush():
            try:
                await asyncio.sleep(SYNC_DEBOUNCE_MS / 1000)
                self._sync_timers.pop(resource, None)
                await self._flush_resource_sync(resource, {"replace": pending["replace"]})
            except asyncio.CancelledError:
                return
            except Exception as err:
                self._emit("syncError", {"resource": resource, "error": err})

        pending["task"] = asyncio.create_task(flush())

    async def _flush_resource_sync(self, resource, opts):
        replace = opts["replace"]
        if resource == "actions":
            await self.registerActions(None, {"replace": replace, "sync": True})
        elif resource == "events":
            await self.registerEvents(None, {"replace": replace, "sync": True})
        elif resource == "subdevices":
            await self.registerSubdevices(None, {"replace": replace, "sync": True})
        elif resource == "connectionProfile":
            await self.registerConnectionProfile({"sync": True})
        elif resource == "connectionStatus":
            await self.registerConnectionStatus({"sync": True})

    async def registerConnectionProfile(self, opts=None):
        sync_opts = normalize_register_opts(opts)
        if self._color is None and self._default_locale is None:
            return {"ok": True, "localOnly": True, "color": None, "defaultLocale": None}
        if not sync_opts["sync"]:
            return {"ok": True, "localOnly": True, "color": self._color, "defaultLocale": self._default_locale}
        return await self.sendAndWaitForResponse(
            "connection/setProfile",
            {"color": self._color, "defaultLocale": self._default_locale},
        )

    async def registerConnectionStatus(self, opts=None):
        sync_opts = normalize_register_opts(opts)
        status = self.statusValue
        status_message = self.statusMessage
        if not sync_opts["sync"]:
            return {"ok": True, "localOnly": True, "status": status, "statusMessage": status_message}
        return await self.sendAndWaitForResponse(
            "connection/setStatus",
            {"status": status, "statusMessage": status_message},
        )

    async def connect(self):
        self._ecdh_private = ec.generate_private_key(ec.SECP256R1())
        self._channel_keys = {}
        self._ws = await websockets.connect(self._url)
        self._listen_task = asyncio.create_task(self._listenLoop())
        self._emit("connected")

    async def close(self):
        self._session_active = False
        for pending in self._sync_timers.values():
            pending["task"].cancel()
        self._sync_timers.clear()
        if self._listen_task:
            self._listen_task.cancel()
            try:
                await self._listen_task
            except asyncio.CancelledError:
                pass
            self._listen_task = None
        if self._ws:
            await self._ws.close()
            self._ws = None
        self._emit("disconnected")

    async def login(self, clientSecret=None, accessToken=None, clientId=None):
        if not clientSecret and not accessToken:
            clientSecret = self._config.get("clientSecret")
        if not clientSecret and not accessToken:
            raise ValueError("login requires clientSecret or accessToken")

        if clientId and clientSecret:
            data = {"clientId": clientId, "clientSecret": clientSecret}
        elif clientSecret:
            data = {"clientSecret": clientSecret}
        else:
            data = {"accessToken": accessToken}

        response = await self.sendAndWaitForResponse("login", data)

        if response and response.get("loggedIn"):
            self._session_active = True
            await self._ensure_hub_client_id()
            for subdevice in self.getSubdevices():
                self._bind_subdevice(subdevice)
            self._emit("loggedIn", response)
            await self._sync_registered_resources()
            return response
        raise RuntimeError(response.get("message", "Login failed") if response else "Login failed")

    async def _sync_registered_resources(self):
        if self.getActions():
            await self.registerActions(None, {"replace": True, "sync": True})
        if self.getEvents():
            await self.registerEvents(None, {"replace": True, "sync": True})
        if self.getSubdevices():
            await self.registerSubdevices(None, {"replace": True, "sync": True})
        if self._color is not None or self._default_locale is not None:
            await self.registerConnectionProfile({"sync": True})
        if self.statusValue is not None:
            await self.registerConnectionStatus({"sync": True})

    async def pair(
        self,
        deviceName="Sclera Client",
        deviceType="desktop",
        requestedPermissions=None,
    ):
        if requestedPermissions is None:
            requestedPermissions = []

        secret = secrets.token_hex(32)
        hash_hex = hashlib.sha256(secret.encode()).hexdigest()

        link_payload = {
            "deviceName": deviceName,
            "deviceType": deviceType,
            "verificationHash": hash_hex,
            "requestedPermissions": requestedPermissions,
        }

        subdevices = self.getSubdevices()
        if subdevices:
            link_payload["proposedSubdevices"] = [sd.toProposed() for sd in subdevices]

        link = await self.sendAndWaitForResponse("link", link_payload)

        device_id = link["deviceId"]
        user_code = link["userCode"]
        self._emit("pairingStarted", {"userCode": user_code, "expiresIn": link.get("expiresIn")})

        while True:
            await asyncio.sleep(3)
            status = await self.sendAndWaitForResponse(
                "link/status",
                {"deviceId": device_id, "verificationSecret": secret},
            )
            if status.get("status") == "PAIRED":
                self._config["clientSecret"] = status["clientSecret"]
                self._config["deviceId"] = device_id
                if self._configPath:
                    self._saveConfig()
                self._emit("paired", status)
                return status

    async def registerActions(self, actions=None, opts=None):
        sync_opts = normalize_register_opts(opts)
        if actions:
            for action in actions:
                super().addAction(action)
                self._bind_catalog_action(action)
        action_list = self.getActions()
        if not sync_opts["sync"]:
            return {
                "ok": True,
                "localOnly": True,
                "actions": [action.export() for action in action_list],
            }
        return await self.sendAndWaitForResponse(
            "actions/setList",
            {
                "actions": [action.export() for action in action_list],
                "replace": sync_opts["replace"],
            },
        )

    async def getActionsRemote(self):
        return await self.sendAndWaitForResponse("actions/getList", {})

    async def execAction(self, actionId, parameters=None, timeout=10000):
        return await self.sendAndWaitForResponse(
            "actions/exec",
            {"actions": [{"action": actionId, "parameters": parameters or {}, "timeout": timeout}]},
            timeout,
        )

    async def getUser(self):
        return await self.sendAndWaitForResponse("users/me", {})

    async def getScopes(self):
        user = await self.getUser()
        if user:
            return user.get("clientPermissions") or user.get("oauthScopes") or []
        return []

    async def registerSubdevices(self, subdevices=None, opts=None):
        sync_opts = normalize_register_opts(opts)
        if subdevices:
            for subdevice in subdevices:
                super().addSubdevice(subdevice)
                self._bind_subdevice(subdevice)
        subdevice_list = self.getSubdevices()
        for subdevice in subdevice_list:
            if not isinstance(subdevice, Subdevice):
                raise TypeError("All subdevices must be Subdevice instances")

        await self._ensure_hub_client_id()
        self._catalog().applySubdeviceActions(self._subdevice_actions)
        self._prepare_subdevice_event_keys(subdevice_list)
        for subdevice in subdevice_list:
            subdevice._refresh_event_bindings()

        if not sync_opts["sync"]:
            return {"ok": True, "localOnly": True, "count": len(subdevice_list)}
        if not subdevice_list:
            return {"ok": True, "localOnly": True, "count": 0}

        response = await self.sendAndWaitForResponse(
            "subdevices/setList",
            {
                "subdevices": [subdevice.export() for subdevice in subdevice_list],
                "replace": sync_opts["replace"],
            },
        )

        listeners = response.get("listeners", []) if isinstance(response, dict) else []
        self._remember_listeners(listeners)
        for listener in listeners:
            await self._send_auth_grant(
                listener.get("listenerClientId"),
                listener.get("listenerPubKey"),
                listener.get("eventId"),
                listener.get("subscriptionId"),
                listener.get("emitterId"),
            )
        return response

    async def registerEvents(self, events=None, opts=None):
        sync_opts = normalize_register_opts(opts)
        if events:
            for event in events:
                super().addEvent(event)
                self._bind_catalog_event(event)
        event_list = self.getEvents()

        await self._ensure_hub_client_id()
        for event in event_list:
            key = self._emitter_channel_key(None, event.id)
            if key not in self._emitter_channel_keys:
                self._emitter_channel_keys[key] = secrets.token_bytes(32)
            event._bindClient(self)

        if not sync_opts["sync"]:
            return {"ok": True, "localOnly": True, "listeners": []}

        response = await self.sendAndWaitForResponse(
            "events/setList",
            {
                "events": [event.export() for event in event_list],
                "replace": sync_opts["replace"],
            },
        )

        listeners = response.get("listeners", []) if isinstance(response, dict) else []
        self._remember_listeners(listeners)
        for listener in listeners:
            await self._send_auth_grant(
                listener.get("listenerClientId"),
                listener.get("listenerPubKey"),
                listener.get("eventId"),
                listener.get("subscriptionId"),
                listener.get("emitterId"),
            )
        return response

    async def emitEvent(
        self,
        eventId,
        payload,
        targetListenerIds=None,
        targetUserIds=None,
        emitterId=None,
        waitForResponse=True,
    ):
        key = self._emitter_channel_key(emitterId, eventId)
        channel_key = self._emitter_channel_keys.get(key)
        if not channel_key:
            raise ValueError(
                f'Event "{eventId}" is not registered. Call registerEvents() or registerSubdevices() first.'
            )

        iv = secrets.token_bytes(12)
        aesgcm = AESGCM(channel_key)
        plaintext = json.dumps(payload).encode("utf-8")
        encrypted = aesgcm.encrypt(iv, plaintext, None)
        ciphertext, auth_tag = encrypted[:-16], encrypted[-16:]

        emit_payload = {
            "eventId": eventId,
            "encryptedPayload": base64.b64encode(ciphertext).decode("ascii"),
            "iv": base64.b64encode(iv).decode("ascii"),
            "authTag": base64.b64encode(auth_tag).decode("ascii"),
            "targetListenerIds": targetListenerIds,
            "targetUserIds": targetUserIds,
        }
        if emitterId:
            emit_payload["emitterId"] = emitterId

        if waitForResponse:
            return await self.sendAndWaitForResponse("events/emit", emit_payload)
        await self.send("events/emit", emit_payload)

    async def subscribeToEvent(self, emitterId, eventId, handler=None, parameters=None):
        if not self._ecdh_private:
            raise RuntimeError("Not connected. Call connect() first.")
        if isinstance(handler, dict) and parameters is None and "handler" in handler:
            parameters = handler.get("parameters")
            handler = handler.get("handler")
        listener_pub = self._ecdh_private.public_key().public_bytes(
            Encoding.X962, PublicFormat.UncompressedPoint
        )
        if handler:
            self._event_callbacks[f"{emitterId}:{eventId}"] = handler
        body = {
            "emitterId": emitterId,
            "eventId": eventId,
            "listenerPubKey": base64.b64encode(listener_pub).decode("ascii"),
        }
        if parameters is not None:
            body["parameters"] = parameters
        return await self.sendAndWaitForResponse("events/subscribe", body)

    async def updateSubscriptionParams(self, emitterId, eventId, parameters):
        return await self.sendAndWaitForResponse(
            "events/updateParams",
            {"emitterId": emitterId, "eventId": eventId, "parameters": parameters},
        )

    async def unsubscribeFromEvent(self, emitterId, eventId):
        self._channel_keys.pop(f"{emitterId}:{eventId}", None)
        self._event_callbacks.pop(f"{emitterId}:{eventId}", None)
        return await self.sendAndWaitForResponse(
            "events/unsubscribe",
            {"emitterId": emitterId, "eventId": eventId},
        )

    def _resolveListenersForMatch(self, eventId, match, emitterId=None):
        map_key = self._listener_params_key(emitterId, eventId)
        listeners = self._listener_params.get(map_key) or {}
        return [
            lid
            for lid, params in listeners.items()
            if match_event_parameters(params or {}, match)
        ]

    def _normalize_emitter_key(self, emitter_id):
        if emitter_id is None or emitter_id == "":
            return None
        if self._hub_client_id and emitter_id == self._hub_client_id:
            return None
        if self._config.get("deviceId") and emitter_id == self._config.get("deviceId"):
            return None
        if ":" not in str(emitter_id):
            return None
        return emitter_id

    def _listener_params_key(self, emitter_id, event_id):
        return f"{self._normalize_emitter_key(emitter_id) or ''}:{event_id}"

    def _remember_listener(self, listener):
        if not listener or not listener.get("listenerClientId") or not listener.get("eventId"):
            return
        map_key = self._listener_params_key(listener.get("emitterId"), listener["eventId"])
        self._listener_params.setdefault(map_key, {})[listener["listenerClientId"]] = (
            listener.get("parameters") or {}
        )

    def _remember_listeners(self, listeners):
        for listener in listeners or []:
            self._remember_listener(listener)

    async def getPendingRequests(self):
        return await self.sendAndWaitForResponse("events/getPendingRequests", {})

    async def approveSubscription(self, subscriptionId):
        return await self.sendAndWaitForResponse("events/approve", {"subscriptionId": subscriptionId})

    async def rejectSubscription(self, subscriptionId):
        return await self.sendAndWaitForResponse("events/reject", {"subscriptionId": subscriptionId})

    async def revokeSubscription(self, listenerClientId, eventId, emitterId):
        return await self.sendAndWaitForResponse(
            "events/revokeSubscription",
            {
                "listenerClientId": listenerClientId,
                "eventId": eventId,
                "emitterId": emitterId,
            },
        )

    async def getEventList(self):
        return await self.sendAndWaitForResponse("events/getList", {})

    async def getSubscriptions(self):
        return await self.sendAndWaitForResponse("events/getSubscriptions", {})

    async def send(self, type, data=None):
        if not self._ws:
            raise RuntimeError("Not connected. Call connect() first.")
        await self._ws.send(json.dumps({"type": type, "data": data if data is not None else {}}))

    async def sendAndWaitForResponse(self, type, data=None, timeout=10):
        message_id = "c_" + uuid.uuid4().hex
        msg = {"type": type, "messageId": message_id}
        if data is not None:
            msg["data"] = data

        future = asyncio.get_event_loop().create_future()
        self._pending[message_id] = future

        await self._ws.send(json.dumps(msg))

        try:
            return await asyncio.wait_for(future, timeout=timeout)
        except asyncio.TimeoutError:
            self._pending.pop(message_id, None)
            raise TimeoutError(f'Timeout waiting for response to "{type}"')

    def on(self, event, handler):
        self._event_handlers.setdefault(event, []).append(handler)
        return self

    def _emit(self, event, *args):
        for handler in self._event_handlers.get(event, []):
            handler(*args)

    async def _listenLoop(self):
        try:
            async for raw in self._ws:
                try:
                    msg = json.loads(raw)
                except json.JSONDecodeError:
                    continue

                type_ = msg.get("type")
                data = msg.get("data")
                error = msg.get("error")
                message_id = msg.get("messageId")

                if message_id and type_ != "ack" and message_id in self._pending:
                    future = self._pending.pop(message_id)
                    if error:
                        future.set_exception(RuntimeError(error.get("message", str(error))))
                    else:
                        future.set_result(data)
                    continue

                if message_id and message_id.startswith("s_"):
                    await self._ws.send(json.dumps({"type": "ack", "messageId": message_id}))

                if type_ == "events/subGranted":
                    await self._handle_sub_granted(data)
                elif type_ == "events/subParamsUpdated":
                    self._handle_sub_params_updated(data)
                elif type_ == "events/authGrant":
                    self._handle_auth_grant(data)
                elif type_ == "events/incoming":
                    self._handle_incoming(data)
                elif type_ == "events/subRequest":
                    self._emit("events/subRequest", data)
                elif type_ == "events/subscriptionRevoked":
                    self._channel_keys.pop(f"{data.get('emitterId')}:{data.get('eventId')}", None)
                    self._event_callbacks.pop(f"{data.get('emitterId')}:{data.get('eventId')}", None)
                    map_key = self._listener_params_key(data.get("emitterId"), data.get("eventId"))
                    listeners = self._listener_params.get(map_key)
                    if listeners is not None:
                        listeners.pop(data.get("listenerClientId"), None)
                    self._emit("events/subscriptionRevoked", data)
                elif type_ == "events/subscriptionRejected":
                    self._emit("events/subscriptionRejected", data)
                elif type_ == "actions/plsExec":
                    await self._handlePlsExec(data, message_id)
                else:
                    self._emit("message", msg)
        except websockets.ConnectionClosed:
            self._session_active = False
            for pending in self._sync_timers.values():
                pending["task"].cancel()
            self._sync_timers.clear()
            self._emit("disconnected")

    async def _send_auth_grant(
        self,
        listener_client_id,
        listener_pub_key,
        event_id,
        subscription_id=None,
        emitter_id=None,
    ):
        if not listener_client_id or not listener_pub_key or not event_id:
            return

        await self._ensure_hub_client_id()
        key = self._emitter_channel_key(emitter_id, event_id)
        channel_key = self._emitter_channel_keys.get(key)
        if not channel_key:
            print(
                f"[sclera] No emitter channel key for {key} — cannot send authGrant",
                flush=True,
            )
            return

        ephemeral = ec.generate_private_key(ec.SECP256R1())
        listener_pub = ec.EllipticCurvePublicKey.from_encoded_point(
            ec.SECP256R1(), base64.b64decode(listener_pub_key)
        )
        shared_secret = ephemeral.exchange(ec.ECDH(), listener_pub)
        encrypt_key = hashlib.sha256(shared_secret).digest()

        iv = secrets.token_bytes(12)
        aesgcm = AESGCM(encrypt_key)
        encrypted = aesgcm.encrypt(iv, channel_key, None)
        ciphertext, auth_tag = encrypted[:-16], encrypted[-16:]

        payload = {
            "targetListenerClientId": listener_client_id,
            "subscriptionId": subscription_id,
            "eventId": event_id,
            "encryptedKey": base64.b64encode(ciphertext).decode("ascii"),
            "iv": base64.b64encode(iv).decode("ascii"),
            "authTag": base64.b64encode(auth_tag).decode("ascii"),
            "emitterPubKey": base64.b64encode(
                ephemeral.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
            ).decode("ascii"),
        }
        if emitter_id:
            payload["emitterId"] = emitter_id

        await self.sendAndWaitForResponse("events/authGrant", payload)

    async def _handle_sub_granted(self, data):
        self._remember_listener(
            {
                "listenerClientId": data.get("listenerClientId"),
                "eventId": data.get("eventId"),
                "emitterId": data.get("emitterId"),
                "parameters": data.get("parameters") or {},
            }
        )
        await self._send_auth_grant(
            data.get("listenerClientId"),
            data.get("listenerPubKey"),
            data.get("eventId"),
            data.get("subscriptionId"),
            data.get("emitterId"),
        )

    def _handle_sub_params_updated(self, data):
        self._remember_listener(
            {
                "listenerClientId": data.get("listenerClientId"),
                "eventId": data.get("eventId"),
                "emitterId": data.get("emitterId"),
                "parameters": data.get("parameters") or {},
            }
        )
        self._emit("events/subParamsUpdated", data)

    def _handle_auth_grant(self, data):
        emitter_id = data.get("emitterId")
        event_id = data.get("eventId")
        encrypted_key = data.get("encryptedKey")
        iv = data.get("iv")
        auth_tag = data.get("authTag")
        emitter_pub_key = data.get("emitterPubKey")

        try:
            emitter_pub = ec.EllipticCurvePublicKey.from_encoded_point(
                ec.SECP256R1(), base64.b64decode(emitter_pub_key)
            )
            shared_secret = self._ecdh_private.exchange(ec.ECDH(), emitter_pub)
            decrypt_key = hashlib.sha256(shared_secret).digest()

            aesgcm = AESGCM(decrypt_key)
            ciphertext = base64.b64decode(encrypted_key) + base64.b64decode(auth_tag)
            plain = aesgcm.decrypt(base64.b64decode(iv), ciphertext, None)
            self._channel_keys[f"{emitter_id}:{event_id}"] = plain
        except Exception:
            pass

    def _handle_incoming(self, data):
        emitter_id = data.get("emitterId")
        event_id = data.get("eventId")
        encrypted_payload = data.get("encryptedPayload")
        iv = data.get("iv")
        auth_tag = data.get("authTag")
        channel_key = self._channel_keys.get(f"{emitter_id}:{event_id}")
        if not channel_key:
            return

        try:
            aesgcm = AESGCM(channel_key)
            ciphertext = base64.b64decode(encrypted_payload) + base64.b64decode(auth_tag)
            plain = aesgcm.decrypt(base64.b64decode(iv), ciphertext, None)
            payload = json.loads(plain.decode("utf-8"))
            handler = self._event_callbacks.get(f"{emitter_id}:{event_id}")
            if handler:
                handler(payload)
            self._emit("events/incoming", {"emitterId": emitter_id, "eventId": event_id, "payload": payload})
        except Exception:
            pass

    def _build_exec_context(self, data):
        external_id = data.get("externalId")
        subdevice_id = data.get("subdeviceId")
        subdevice = self.getSubdevice(external_id) if external_id else None
        target_id = subdevice_id
        if not target_id and external_id:
            parent_id = self._hub_client_id or self._config.get("deviceId")
            if parent_id:
                target_id = build_subdevice_public_id(parent_id, external_id)
        return {
            "externalId": external_id,
            "targetId": target_id,
            "subdeviceId": target_id,
            "subdevice": subdevice,
        }

    async def _handlePlsExec(self, data, message_id):
        action_name = data.get("actionName")
        parameters = data.get("parameters", {})
        caller = data.get("caller")
        external_id = data.get("externalId")
        subdevice_id = data.get("subdeviceId")

        action = self.getAction(action_name)
        if not action and external_id:
            action = self._subdevice_actions.get(external_id, {}).get(action_name)

        try:
            if not action:
                raise RuntimeError(
                    f"Unknown action: {action_name}{f' for {external_id}' if external_id else ''}"
                )
            result = await action.exec(
                parameters,
                caller,
                self._build_exec_context({"externalId": external_id, "subdeviceId": subdevice_id}),
            )
            await self._ws.send(
                json.dumps({"type": "actions/plsExec", "data": result, "messageId": message_id})
            )
        except Exception as exc:
            await self._ws.send(
                json.dumps(
                    {
                        "type": "actions/plsExec",
                        "error": {"message": str(exc)},
                        "messageId": message_id,
                    }
                )
            )

    def _loadConfig(self):
        try:
            if os.path.exists(self._configPath):
                with open(self._configPath, "r") as f:
                    self._config = json.load(f)
        except Exception:
            self._config = {}

    def _saveConfig(self):
        if not self._configPath:
            return
        os.makedirs(os.path.dirname(self._configPath) or ".", exist_ok=True)
        with open(self._configPath, "w") as f:
            json.dump(self._config, f, indent=2)
