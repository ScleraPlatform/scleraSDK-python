import asyncio
import base64
import hashlib
import hmac
import json
import random
import secrets
import time

import httpx
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from .resource_host import ResourceHost
from .subdevice import Subdevice
from .color import normalize_optional_color
from .i18n import assert_valid_default_locale
from .event_parameter_match import match_event_parameters


class WebhookSignatureError(Exception):
    """Raised when a Sclera webhook signature cannot be verified."""


class App(ResourceHost):
    def __init__(
        self,
        clientId,
        clientSecret,
        scleraUrl="https://apisclera.darye.dev",
        apiBasePath="",
        webhookSigningSecret=None,
        isHub=False,
        color=None,
        heartbeat=True,
        actions=None,
        events=None,
        subdevices=None,
    ):
        super().__init__(actions=actions, events=events, subdevices=subdevices)
        self._clientId = clientId
        self._clientSecret = clientSecret
        self._scleraUrl = scleraUrl.rstrip("/")
        raw_api = apiBasePath or ""
        trimmed = raw_api.rstrip("/")
        self._apiBasePath = "" if trimmed == "" else (trimmed if trimmed.startswith("/") else f"/{trimmed}")
        self._webhookSigningSecret = webhookSigningSecret
        self._isHub = bool(isHub)
        self._color = None
        self._default_locale = None
        self._subdevice_actions = {}
        self._event_handlers = {}
        self._heartbeat_enabled = heartbeat is not False
        self._heartbeat_task = None

        self._ecdh_private = ec.generate_private_key(ec.SECP256R1())
        self._emitter_channel_keys = {}
        self._channel_keys = {}
        self._event_callbacks = {}
        self._listener_params = {}
        self._app_internal_id = None

        if color is not None:
            self.setColor(color)
        self._ensure_heartbeat()

    def close(self):
        """Stop the periodic liveness heartbeat. Call this when shutting down."""
        if self._heartbeat_task is not None:
            self._heartbeat_task.cancel()
            self._heartbeat_task = None

    def setColor(self, color):
        self._color = normalize_optional_color(color)
        return self

    def setDefaultLocale(self, locale):
        """Locale that this connection's statusMessage base text is written
        in. Purely documentary; defaults to "en" server-side when omitted."""
        assert_valid_default_locale(locale, "App")
        self._default_locale = locale
        return self

    @property
    def defaultLocale(self):
        return self._default_locale

    async def registerConnectionProfile(self):
        if self._color is None and self._default_locale is None:
            return {"success": True, "color": None, "defaultLocale": None}
        async with httpx.AsyncClient() as client:
            response = await client.put(
                self._rest(f"/oauth/apps/{self._clientId}/profile"),
                headers={
                    "Authorization": self._basic_auth(),
                    "Content-Type": "application/json",
                },
                json={"color": self._color, "defaultLocale": self._default_locale},
            )
            response.raise_for_status()
            return response.json()

    def _rest(self, path):
        self._ensure_heartbeat()
        normalized = path if path.startswith("/") else f"/{path}"
        return f"{self._scleraUrl}{self._apiBasePath}{normalized}"

    def _ensure_heartbeat(self):
        if not self._heartbeat_enabled or self._heartbeat_task is not None:
            return
        if not self._clientId or not self._clientSecret:
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        self._heartbeat_task = loop.create_task(self._heartbeat_loop())

    async def _heartbeat_loop(self):
        while True:
            try:
                await self._send_heartbeat()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                print(f"[sclera/app] heartbeat failed: {exc}", flush=True)
            await asyncio.sleep(30 + random.random() * 5)

    async def _send_heartbeat(self):
        async with httpx.AsyncClient() as client:
            response = await client.post(
                self._rest("/oauth/heartbeat"),
                headers={
                    "Authorization": self._basic_auth(),
                    "Content-Type": "application/json",
                },
                json={},
            )
            response.raise_for_status()

    async def registerActions(self, actions=None, replace=True):
        if actions:
            for action in actions:
                self.addAction(action)
        action_list = self.getActions()

        async with httpx.AsyncClient() as client:
            response = await client.put(
                self._rest(f"/oauth/apps/{self._clientId}/actions"),
                headers={
                    "Authorization": self._basic_auth(),
                    "Content-Type": "application/json",
                },
                json={
                    "actions": [action.export() for action in action_list],
                    "replace": replace,
                },
            )
            response.raise_for_status()
            result = response.json()
        if self._color is not None or self._default_locale is not None:
            await self.registerConnectionProfile()
        return result

    async def fetchRegisteredActions(self):
        async with httpx.AsyncClient() as client:
            response = await client.get(
                self._rest(f"/oauth/apps/{self._clientId}/actions"),
                headers={"Authorization": self._basic_auth()},
            )
            response.raise_for_status()
            return response.json()

    async def registerSubdevices(self, subdevices=None, replace=True, accessToken=None):
        if subdevices:
            for subdevice in subdevices:
                self.addSubdevice(subdevice)
        subdevice_list = self.getSubdevices()
        for subdevice in subdevice_list:
            if not isinstance(subdevice, Subdevice):
                raise TypeError("All subdevices must be Subdevice instances")
        self._catalog().applySubdeviceActions(self._subdevice_actions)

        headers = {
            "Authorization": self._basic_auth(),
            "Content-Type": "application/json",
        }
        if accessToken:
            headers["Authorization"] = f"Bearer {accessToken}"

        async with httpx.AsyncClient() as client:
            response = await client.put(
                self._rest(f"/oauth/apps/{self._clientId}/subdevices"),
                headers=headers,
                json={
                    "subdevices": [subdevice.export() for subdevice in subdevice_list],
                    "replace": replace,
                },
            )
            response.raise_for_status()
            result = response.json()
        if self._color is not None or self._default_locale is not None:
            await self.registerConnectionProfile()
        return result

    async def execAction(self, actionId, parameters, timeout=10000, access_token=None):
        if not access_token:
            raise ValueError("execAction requires an access_token")

        async with httpx.AsyncClient() as client:
            response = await client.post(
                self._rest("/actions/exec"),
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Content-Type": "application/json",
                },
                json={
                    "actions": [
                        {"action": actionId, "parameters": parameters or {}, "timeout": timeout}
                    ]
                },
            )
            response.raise_for_status()
            return response.json()

    async def registerEvents(self, events=None, replace=True):
        if events:
            for event in events:
                self.addEvent(event)
        event_list = self.getEvents()

        for event in event_list:
            if event.id not in self._emitter_channel_keys:
                self._emitter_channel_keys[event.id] = secrets.token_bytes(32)
            event._bindClient(self)

        async with httpx.AsyncClient() as client:
            response = await client.put(
                self._rest(f"/events/types?replace={'true' if replace else 'false'}"),
                headers={
                    "Authorization": self._basic_auth(),
                    "Content-Type": "application/json",
                },
                json=[event.export() for event in event_list],
            )
            response.raise_for_status()
            payload = response.json()

        listeners = payload.get("listeners", []) if isinstance(payload, dict) else []
        self._remember_listeners(listeners)
        for listener in listeners:
            await self._send_auth_grant(
                listener.get("listenerClientId"),
                listener.get("listenerPubKey"),
                listener.get("eventId"),
                listener.get("subscriptionId"),
                listener.get("emitterId"),
            )
        return payload

    async def emitEvent(self, eventId, payload, targetListenerIds=None, targetUserIds=None, emitterId=None):
        channel_key = self._emitter_channel_keys.get(eventId)
        if not channel_key:
            raise ValueError(f'Event "{eventId}" not registered. Call registerEvents() first.')

        iv = secrets.token_bytes(12)
        aesgcm = AESGCM(channel_key)
        plaintext = json.dumps(payload).encode("utf-8")
        encrypted = aesgcm.encrypt(iv, plaintext, None)
        ciphertext, auth_tag = encrypted[:-16], encrypted[-16:]

        body = {
            "eventId": eventId,
            "encryptedPayload": base64.b64encode(ciphertext).decode("ascii"),
            "iv": base64.b64encode(iv).decode("ascii"),
            "authTag": base64.b64encode(auth_tag).decode("ascii"),
            "targetListenerIds": targetListenerIds,
            "targetUserIds": targetUserIds,
        }
        if emitterId:
            body["emitterId"] = emitterId

        async with httpx.AsyncClient() as client:
            response = await client.post(
                self._rest("/events/emit"),
                headers={
                    "Authorization": self._basic_auth(),
                    "Content-Type": "application/json",
                },
                json=body,
            )
            response.raise_for_status()
            result = response.json()

        grants = result.get("pendingAuthGrants") if isinstance(result, dict) else None
        if isinstance(grants, list):
            for grant in grants:
                try:
                    await self._send_auth_grant(
                        grant.get("listenerClientId"),
                        grant.get("listenerPubKey"),
                        grant.get("eventId"),
                        grant.get("subscriptionId"),
                        grant.get("emitterId") or emitterId,
                    )
                except Exception as exc:
                    print(f"[sclera/app] Failed to send pending authGrant: {exc}", flush=True)
        return result

    async def subscribeToEvent(self, emitterId, eventId, handler=None, parameters=None):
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
        async with httpx.AsyncClient() as client:
            response = await client.post(
                self._rest("/events/subscribe"),
                headers={
                    "Authorization": self._basic_auth(),
                    "Content-Type": "application/json",
                },
                json=body,
            )
            response.raise_for_status()
            return response.json()

    async def updateSubscriptionParams(self, emitterId, eventId, parameters):
        async with httpx.AsyncClient() as client:
            response = await client.post(
                self._rest("/events/updateParams"),
                headers={
                    "Authorization": self._basic_auth(),
                    "Content-Type": "application/json",
                },
                json={"emitterId": emitterId, "eventId": eventId, "parameters": parameters},
            )
            response.raise_for_status()
            return response.json()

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
        if self._app_internal_id and emitter_id == self._app_internal_id:
            return None
        return emitter_id

    def _listener_params_key(self, emitter_id, event_id):
        return f"{self._normalize_emitter_key(emitter_id) or ''}:{event_id}"

    def _remember_listener(self, listener):
        if not listener or not listener.get("listenerClientId") or not listener.get("eventId"):
            return
        raw = listener.get("emitterId")
        if raw and isinstance(raw, str) and ":" not in raw and not self._app_internal_id:
            self._app_internal_id = raw
        map_key = self._listener_params_key(raw, listener["eventId"])
        self._listener_params.setdefault(map_key, {})[listener["listenerClientId"]] = (
            listener.get("parameters") or {}
        )

    def _remember_listeners(self, listeners):
        for listener in listeners or []:
            self._remember_listener(listener)

    async def unsubscribeFromEvent(self, emitterId, eventId):
        self._channel_keys.pop(f"{emitterId}:{eventId}", None)
        self._event_callbacks.pop(f"{emitterId}:{eventId}", None)
        async with httpx.AsyncClient() as client:
            response = await client.post(
                self._rest("/events/unsubscribe"),
                headers={
                    "Authorization": self._basic_auth(),
                    "Content-Type": "application/json",
                },
                json={"emitterId": emitterId, "eventId": eventId},
            )
            response.raise_for_status()
            return response.json()

    async def getPendingRequests(self):
        async with httpx.AsyncClient() as client:
            response = await client.get(
                self._rest("/events/pending"),
                headers={"Authorization": self._basic_auth()},
            )
            response.raise_for_status()
            return response.json()

    async def approveSubscription(self, subscriptionId):
        async with httpx.AsyncClient() as client:
            response = await client.post(
                self._rest("/events/approve"),
                headers={
                    "Authorization": self._basic_auth(),
                    "Content-Type": "application/json",
                },
                json={"subscriptionId": subscriptionId},
            )
            response.raise_for_status()
            return response.json()

    async def rejectSubscription(self, subscriptionId):
        async with httpx.AsyncClient() as client:
            response = await client.post(
                self._rest("/events/reject"),
                headers={
                    "Authorization": self._basic_auth(),
                    "Content-Type": "application/json",
                },
                json={"subscriptionId": subscriptionId},
            )
            response.raise_for_status()
            return response.json()

    async def revokeSubscription(self, listenerClientId, eventId, emitterId):
        async with httpx.AsyncClient() as client:
            response = await client.post(
                self._rest("/events/revoke"),
                headers={
                    "Authorization": self._basic_auth(),
                    "Content-Type": "application/json",
                },
                json={
                    "listenerClientId": listenerClientId,
                    "eventId": eventId,
                    "emitterId": emitterId,
                },
            )
            response.raise_for_status()
            return response.json()

    async def getSubscriptions(self):
        async with httpx.AsyncClient() as client:
            response = await client.get(
                self._rest("/events/subscriptions"),
                headers={"Authorization": self._basic_auth()},
            )
            response.raise_for_status()
            return response.json()

    async def handle_webhook(
        self,
        body: dict,
        raw_body: "bytes | str | None" = None,
        headers: "dict | None" = None,
    ) -> dict:
        if self._webhookSigningSecret is not None:
            if raw_body is None or headers is None:
                raise ValueError(
                    "raw_body and headers are required when webhookSigningSecret is set"
                )
            App.verify_webhook_signature(
                raw_body=raw_body,
                headers=headers,
                signing_secret=self._webhookSigningSecret,
            )

        if "type" in body and "data" in body:
            type_ = body.get("type")
            data = body.get("data")

            if type_ == "events/subGranted":
                self._handle_sub_granted(data)
                return {"ok": True}
            if type_ == "events/subParamsUpdated":
                self._handle_sub_params_updated(data)
                return {"ok": True}
            if type_ == "events/authGrant":
                self._handle_auth_grant(data)
                return {"ok": True}
            if type_ == "events/incoming":
                self._handle_incoming(data)
                return {"ok": True}
            if type_ == "events/subRequest":
                self._emit("events/subRequest", data)
                return {"ok": True}
            if type_ == "events/subscriptionRevoked":
                self._channel_keys.pop(f"{data.get('emitterId')}:{data.get('eventId')}", None)
                self._event_callbacks.pop(f"{data.get('emitterId')}:{data.get('eventId')}", None)
                map_key = self._listener_params_key(data.get("emitterId"), data.get("eventId"))
                listeners = self._listener_params.get(map_key)
                if listeners is not None:
                    listeners.pop(data.get("listenerClientId"), None)
                self._emit("events/subscriptionRevoked", data)
                return {"ok": True}
            if type_ == "events/subscriptionRejected":
                self._emit("events/subscriptionRejected", data)
                return {"ok": True}
            if type_ == "actions/plsExec":
                action_name = data.get("action")
                parameters = data.get("parameters", {})
                caller = data.get("caller")
                external_id = data.get("externalId")
                subdevice_id = data.get("subdeviceId")

                action = self.getAction(action_name)
                if not action and external_id:
                    action = self._subdevice_actions.get(external_id, {}).get(action_name)
                if not action:
                    return {
                        "error": {
                            "message": f"Unknown action: {action_name}{f' for {external_id}' if external_id else ''}"
                        }
                    }

                exec_context = {
                    "externalId": external_id,
                    "targetId": subdevice_id,
                    "subdeviceId": subdevice_id,
                    "subdevice": self.getSubdevice(external_id) if external_id else None,
                }
                try:
                    return await action.exec(parameters, caller, exec_context)
                except Exception as exc:
                    return {"error": {"message": str(exc)}}
            return {"ok": True}

        action_name = body.get("action")
        parameters = body.get("parameters", {})
        caller = body.get("caller")

        action = self.getAction(action_name)
        if not action:
            raise ValueError(f"Unknown action: {action_name}")

        return await action.exec(parameters, caller)

    def on(self, event, handler):
        self._event_handlers.setdefault(event, []).append(handler)
        return self

    def _emit(self, event, *args):
        for handler in self._event_handlers.get(event, []):
            handler(*args)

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

        channel_key = self._emitter_channel_keys.get(event_id)
        if not channel_key:
            print(
                f"[sclera/app] No emitter channel key for {event_id} — cannot send authGrant",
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

        async with httpx.AsyncClient() as client:
            response = await client.post(
                self._rest("/events/authGrant"),
                headers={
                    "Authorization": self._basic_auth(),
                    "Content-Type": "application/json",
                },
                json=payload,
            )
            response.raise_for_status()

    def _handle_sub_granted(self, data):
        import asyncio

        self._remember_listener(
            {
                "listenerClientId": data.get("listenerClientId"),
                "eventId": data.get("eventId"),
                "emitterId": data.get("emitterId"),
                "parameters": data.get("parameters") or {},
            }
        )
        try:
            asyncio.create_task(
                self._send_auth_grant(
                    data.get("listenerClientId"),
                    data.get("listenerPubKey"),
                    data.get("eventId"),
                    data.get("subscriptionId"),
                    data.get("emitterId"),
                )
            )
        except RuntimeError:
            pass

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
            self._emit(
                "events/incoming",
                {"emitterId": emitter_id, "eventId": event_id, "payload": payload},
            )
        except Exception:
            pass

    @staticmethod
    def verify_webhook_signature(
        raw_body: "bytes | str",
        headers: dict,
        signing_secret: str,
        tolerance_seconds: int = 300,
    ) -> None:
        lower_headers = {k.lower(): v for k, v in headers.items()}

        sig_header = lower_headers.get("x-sclera-signature")
        ts_header = lower_headers.get("x-sclera-timestamp")

        if not sig_header or not ts_header:
            raise WebhookSignatureError(
                "Missing X-Sclera-Signature or X-Sclera-Timestamp headers"
            )

        try:
            ts = int(ts_header)
        except ValueError:
            raise WebhookSignatureError("Invalid X-Sclera-Timestamp value")

        age = abs(int(time.time()) - ts)
        if age > tolerance_seconds:
            raise WebhookSignatureError(
                f"Webhook timestamp too old ({age}s > {tolerance_seconds}s tolerance)"
            )

        body_str = raw_body if isinstance(raw_body, str) else raw_body.decode("utf-8")
        signed_payload = f"{ts}.{body_str}"

        secret_hash_hex = hashlib.sha256(signing_secret.encode("utf-8")).hexdigest()
        key = bytes.fromhex(secret_hash_hex)
        expected_mac = hmac.new(key, signed_payload.encode("utf-8"), hashlib.sha256).hexdigest()
        expected = f"sha256={expected_mac}"

        if not hmac.compare_digest(expected, sig_header):
            raise WebhookSignatureError("Webhook signature mismatch")

    def _basic_auth(self):
        token = base64.b64encode(f"{self._clientId}:{self._clientSecret}".encode()).decode()
        return f"Basic {token}"
