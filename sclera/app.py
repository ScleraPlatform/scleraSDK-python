import base64
import hashlib
import hmac
import json
import os
import time
from typing import Any, Callable, Optional

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM


class WebhookSignatureError(Exception):
    """Raised when a Sclera webhook signature cannot be verified."""


class App:
    def __init__(
        self,
        clientId,
        clientSecret,
        scleraUrl="http://localhost:3000",
        apiBasePath="",
        webhookSigningSecret=None,
    ):
        base = scleraUrl.rstrip("/")
        path = (apiBasePath or "").strip("/")
        self._scleraUrl = f"{base}/{path}" if path else base
        self._clientId = clientId
        self._clientSecret = clientSecret
        self._webhookSigningSecret = webhookSigningSecret
        self._actions: dict = {}
        self._events: dict = {}

        self._ecdh_private = ec.generate_private_key(ec.SECP256R1())
        self._emitter_channel_keys: dict[str, bytes] = {}
        self._channel_keys: dict[str, bytes] = {}
        self._event_callbacks: dict[str, Callable] = {}
        self._event_handlers: dict[str, list[Callable]] = {}

    # ── Actions ───────────────────────────────────────────────────────────────

    async def registerActions(self, actions):
        for action in actions:
            self._actions[action.id] = action

        async with httpx.AsyncClient() as client:
            response = await client.put(
                f"{self._scleraUrl}/oauth/apps/{self._clientId}/actions",
                headers={
                    "Authorization": self._basic_auth(),
                    "Content-Type": "application/json",
                },
                json=[a.export() for a in actions],
            )
            response.raise_for_status()
            return response.json()

    async def getActions(self):
        async with httpx.AsyncClient() as client:
            response = await client.get(
                f"{self._scleraUrl}/oauth/apps/{self._clientId}/actions",
                headers={"Authorization": self._basic_auth()},
            )
            response.raise_for_status()
            return response.json()

    async def execAction(self, actionId, parameters, timeout=10000, access_token=None):
        if not access_token:
            raise ValueError("execAction requires an access_token")

        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{self._scleraUrl}/actions/exec",
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Content-Type": "application/json",
                },
                json={
                    "actions": [
                        {
                            "action": actionId,
                            "parameters": parameters or {},
                            "timeout": timeout,
                        }
                    ]
                },
            )
            response.raise_for_status()
            return response.json()

    # ── Events — emitter ──────────────────────────────────────────────────────

    async def registerEvents(self, events):
        for event in events:
            if event.id not in self._emitter_channel_keys:
                self._emitter_channel_keys[event.id] = os.urandom(32)
            event._bind_client(self)
            self._events[event.id] = event

        response = await self._put("/events/types", [e.export() for e in events])
        listeners = response.get("listeners") or []
        await asyncio_gather(
            *[
                self._send_auth_grant(
                    l["listenerClientId"],
                    l["listenerPubKey"],
                    l["eventId"],
                    l.get("subscriptionId"),
                )
                for l in listeners
            ]
        )
        return response

    async def emit_event(self, eventId: str, payload: dict):
        channel_key = self._emitter_channel_keys.get(eventId)
        if not channel_key:
            raise RuntimeError(
                f'Event "{eventId}" not registered. Call registerEvents() first.'
            )

        iv = os.urandom(12)
        aesgcm = AESGCM(channel_key)
        ct = aesgcm.encrypt(iv, json.dumps(payload).encode("utf-8"), None)
        auth_tag = ct[-16:]
        ciphertext = ct[:-16]

        return await self._post(
            "/events/emit",
            {
                "eventId": eventId,
                "encryptedPayload": base64.b64encode(ciphertext).decode(),
                "iv": base64.b64encode(iv).decode(),
                "authTag": base64.b64encode(auth_tag).decode(),
            },
        )

    # ── Events — listener ─────────────────────────────────────────────────────

    async def subscribe_to_event(self, emitterId: str, eventId: str, handler: Callable):
        listener_pub_key = self._ecdh_public_b64()
        self._event_callbacks[f"{emitterId}:{eventId}"] = handler
        return await self._post(
            "/events/subscribe",
            {
                "emitterId": emitterId,
                "eventId": eventId,
                "listenerPubKey": listener_pub_key,
            },
        )

    async def unsubscribe_from_event(self, emitterId: str, eventId: str):
        self._channel_keys.pop(f"{emitterId}:{eventId}", None)
        self._event_callbacks.pop(f"{emitterId}:{eventId}", None)
        return await self._post(
            "/events/unsubscribe",
            {"emitterId": emitterId, "eventId": eventId},
        )

    # ── Webhook handling ──────────────────────────────────────────────────────

    async def process_webhook(
        self,
        body: dict,
        raw_body: "bytes | str | None" = None,
        headers: "dict | None" = None,
    ) -> tuple[int, Any]:
        """
        Handle a Sclera webhook POST body ({ type, data }).
        Returns (status_code, response_body).
        """
        if self._webhookSigningSecret is not None:
            if raw_body is None or headers is None:
                raise ValueError(
                    "raw_body and headers are required when webhookSigningSecret is set"
                )
            try:
                self.verify_webhook_signature(
                    raw_body=raw_body,
                    headers=headers,
                    signing_secret=self._webhookSigningSecret,
                )
            except WebhookSignatureError as err:
                return 401, {"error": {"message": str(err)}}

        msg_type = body.get("type")
        data = body.get("data") or {}

        if msg_type == "actions/plsExec":
            action_name = data.get("action")
            parameters = data.get("parameters") or {}
            caller = data.get("caller")
            action = self._actions.get(action_name)
            if not action:
                return 404, {"error": {"message": f"Unknown action: {action_name}"}}
            try:
                result = await action.exec(parameters, caller)
                return 200, result
            except Exception as err:
                return 500, {"error": {"message": str(err)}}

        if msg_type == "events/subGranted":
            await self._handle_sub_granted(data)
            return 200, {"ok": True}

        if msg_type == "events/authGrant":
            self._handle_auth_grant(data)
            return 200, {"ok": True}

        if msg_type == "events/incoming":
            self._handle_incoming(data)
            return 200, {"ok": True}

        if msg_type == "events/subRequest":
            self._emit_handler("events/subRequest", data)
            return 200, {"ok": True}

        if msg_type == "events/subscriptionRevoked":
            key = f"{data.get('emitterId')}:{data.get('eventId')}"
            self._channel_keys.pop(key, None)
            self._event_callbacks.pop(key, None)
            self._emit_handler("events/subscriptionRevoked", data)
            return 200, {"ok": True}

        if msg_type == "events/subscriptionRejected":
            self._emit_handler("events/subscriptionRejected", data)
            return 200, {"ok": True}

        return 200, {"ok": True}

    async def handle_webhook(
        self,
        body: dict,
        raw_body: "bytes | str | None" = None,
        headers: "dict | None" = None,
    ) -> dict:
        """Legacy helper: expects flat { action, parameters, caller } body."""
        if self._webhookSigningSecret is not None:
            if raw_body is None or headers is None:
                raise ValueError(
                    "raw_body and headers are required when webhookSigningSecret is set"
                )
            self.verify_webhook_signature(
                raw_body=raw_body,
                headers=headers,
                signing_secret=self._webhookSigningSecret,
            )

        action_name = body.get("action")
        parameters = body.get("parameters", {})
        caller = body.get("caller")

        action = self._actions.get(action_name)
        if not action:
            raise ValueError(f"Unknown action: {action_name}")

        return await action.exec(parameters, caller)

    def on(self, event: str, handler: Callable):
        if event not in self._event_handlers:
            self._event_handlers[event] = []
        self._event_handlers[event].append(handler)
        return self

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

    # ── Internal crypto / HTTP ─────────────────────────────────────────────────

    def _ecdh_public_b64(self) -> str:
        pub = self._ecdh_private.public_key()
        raw = pub.public_bytes(
            encoding=serialization.Encoding.X962,
            format=serialization.PublicFormat.UncompressedPoint,
        )
        return base64.b64encode(raw).decode()

    @staticmethod
    def _pub_key_from_b64(b64_key: str):
        raw = base64.b64decode(b64_key)
        return ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), raw)

    @staticmethod
    def _derive_shared_key(private_key, peer_b64: str) -> bytes:
        peer = App._pub_key_from_b64(peer_b64)
        shared = private_key.exchange(ec.ECDH(), peer)
        return hashlib.sha256(shared).digest()

    async def _send_auth_grant(
        self,
        listener_client_id: str,
        listener_pub_key: str,
        event_id: str,
        subscription_id: Optional[str] = None,
    ):
        channel_key = self._emitter_channel_keys.get(event_id)
        if not channel_key:
            return

        ephemeral = ec.generate_private_key(ec.SECP256R1())
        encrypt_key = self._derive_shared_key(ephemeral, listener_pub_key)

        iv = os.urandom(12)
        aesgcm = AESGCM(encrypt_key)
        ct = aesgcm.encrypt(iv, channel_key, None)
        auth_tag = ct[-16:]
        ciphertext = ct[:-16]

        await self._post(
            "/events/authGrant",
            {
                "targetListenerClientId": listener_client_id,
                "subscriptionId": subscription_id,
                "eventId": event_id,
                "encryptedKey": base64.b64encode(ciphertext).decode(),
                "iv": base64.b64encode(iv).decode(),
                "authTag": base64.b64encode(auth_tag).decode(),
                "emitterPubKey": base64.b64encode(
                    ephemeral.public_key().public_bytes(
                        encoding=serialization.Encoding.X962,
                        format=serialization.PublicFormat.UncompressedPoint,
                    )
                ).decode(),
            },
        )

    async def _handle_sub_granted(self, data: dict):
        try:
            await self._send_auth_grant(
                data["listenerClientId"],
                data["listenerPubKey"],
                data["eventId"],
                data.get("subscriptionId"),
            )
        except Exception as err:
            print(f"[sclera/app] Failed to send authGrant: {err}")

    def _handle_auth_grant(self, data: dict):
        try:
            decrypt_key = self._derive_shared_key(
                self._ecdh_private, data["emitterPubKey"]
            )
            iv = base64.b64decode(data["iv"])
            auth_tag = base64.b64decode(data["authTag"])
            ciphertext = base64.b64decode(data["encryptedKey"])
            aesgcm = AESGCM(decrypt_key)
            channel_key = aesgcm.decrypt(iv, ciphertext + auth_tag, None)
            key = f"{data['emitterId']}:{data['eventId']}"
            self._channel_keys[key] = channel_key
        except Exception as err:
            print(
                f"[sclera/app] Failed to decrypt authGrant for "
                f"{data.get('emitterId')}:{data.get('eventId')}: {err}"
            )

    def _handle_incoming(self, data: dict):
        key = f"{data['emitterId']}:{data['eventId']}"
        channel_key = self._channel_keys.get(key)
        if not channel_key:
            return
        try:
            iv = base64.b64decode(data["iv"])
            auth_tag = base64.b64decode(data["authTag"])
            ciphertext = base64.b64decode(data["encryptedPayload"])
            aesgcm = AESGCM(channel_key)
            plain = aesgcm.decrypt(iv, ciphertext + auth_tag, None)
            payload = json.loads(plain.decode("utf-8"))

            handler = self._event_callbacks.get(key)
            if handler:
                handler(payload)
            self._emit_handler(
                "events/incoming",
                {"emitterId": data["emitterId"], "eventId": data["eventId"], "payload": payload},
            )
        except Exception as err:
            print(
                f"[sclera/app] Failed to decrypt event "
                f"{data.get('emitterId')}:{data.get('eventId')}: {err}"
            )

    def _emit_handler(self, event: str, *args):
        for handler in self._event_handlers.get(event, []):
            handler(*args)

    async def _post(self, path: str, body: dict):
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{self._scleraUrl}{path}",
                headers={
                    "Authorization": self._basic_auth(),
                    "Content-Type": "application/json",
                },
                json=body,
            )
            response.raise_for_status()
            return response.json()

    async def _put(self, path: str, body):
        async with httpx.AsyncClient() as client:
            response = await client.put(
                f"{self._scleraUrl}{path}",
                headers={
                    "Authorization": self._basic_auth(),
                    "Content-Type": "application/json",
                },
                json=body,
            )
            response.raise_for_status()
            return response.json()

    def _basic_auth(self):
        token = base64.b64encode(
            f"{self._clientId}:{self._clientSecret}".encode()
        ).decode()
        return f"Basic {token}"


async def asyncio_gather(*coros):
    import asyncio

    if not coros:
        return
    await asyncio.gather(*coros)
