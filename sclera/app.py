import base64
import hashlib
import hmac
import time
import httpx
import secrets
import json

from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat


class WebhookSignatureError(Exception):
    """Raised when a Sclera webhook signature cannot be verified."""


class App:
    def __init__(
        self,
        clientId,
        clientSecret,
        scleraUrl="https://apisclera.darye.dev",
        webhookSigningSecret=None,
    ):
        self._clientId = clientId
        self._clientSecret = clientSecret
        self._scleraUrl = scleraUrl
        self._webhookSigningSecret = webhookSigningSecret
        self._actions = {}
        self._event_handlers = {}

        self._ecdh_private = ec.generate_private_key(ec.SECP256R1())
        self._emitter_channel_keys = {}
        self._channel_keys = {}
        self._event_callbacks = {}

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
                        {"action": actionId, "parameters": parameters or {}, "timeout": timeout}
                    ]
                },
            )
            response.raise_for_status()
            return response.json()

    # Event system - Emitter

    async def registerEvents(self, events):
        for event in events:
            if event.id not in self._emitter_channel_keys:
                self._emitter_channel_keys[event.id] = secrets.token_bytes(32)
            event._bindClient(self)

        async with httpx.AsyncClient() as client:
            response = await client.put(
                f"{self._scleraUrl}/events/types",
                headers={
                    "Authorization": self._basic_auth(),
                    "Content-Type": "application/json",
                },
                json=[e.export() for e in events],
            )
            response.raise_for_status()
            payload = response.json()

        listeners = payload.get("listeners", []) if isinstance(payload, dict) else []
        for listener in listeners:
            await self._send_auth_grant(
                listener.get("listenerClientId"),
                listener.get("listenerPubKey"),
                listener.get("eventId"),
                listener.get("subscriptionId"),
            )

    async def emitEvent(self, eventId, payload, targetListenerIds=None, targetUserIds=None):
        channel_key = self._emitter_channel_keys.get(eventId)
        if not channel_key:
            raise ValueError(f'Event "{eventId}" not registered. Call registerEvents() first.')

        iv = secrets.token_bytes(12)
        aesgcm = AESGCM(channel_key)
        plaintext = json.dumps(payload).encode("utf-8")
        encrypted = aesgcm.encrypt(iv, plaintext, None)
        ciphertext, auth_tag = encrypted[:-16], encrypted[-16:]

        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{self._scleraUrl}/events/emit",
                headers={
                    "Authorization": self._basic_auth(),
                    "Content-Type": "application/json",
                },
                json={
                    "eventId": eventId,
                    "encryptedPayload": base64.b64encode(ciphertext).decode("ascii"),
                    "iv": base64.b64encode(iv).decode("ascii"),
                    "authTag": base64.b64encode(auth_tag).decode("ascii"),
                    "targetListenerIds": targetListenerIds,
                    "targetUserIds": targetUserIds,
                },
            )
            response.raise_for_status()
            return response.json()

    # Event system - Listener

    async def subscribeToEvent(self, emitterId, eventId, handler):
        listener_pub = self._ecdh_private.public_key().public_bytes(
            Encoding.X962, PublicFormat.UncompressedPoint
        )
        self._event_callbacks[f"{emitterId}:{eventId}"] = handler
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{self._scleraUrl}/events/subscribe",
                headers={
                    "Authorization": self._basic_auth(),
                    "Content-Type": "application/json",
                },
                json={
                    "emitterId": emitterId,
                    "eventId": eventId,
                    "listenerPubKey": base64.b64encode(listener_pub).decode("ascii"),
                },
            )
            response.raise_for_status()
            return response.json()

    async def unsubscribeFromEvent(self, emitterId, eventId):
        self._channel_keys.pop(f"{emitterId}:{eventId}", None)
        self._event_callbacks.pop(f"{emitterId}:{eventId}", None)
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{self._scleraUrl}/events/unsubscribe",
                headers={
                    "Authorization": self._basic_auth(),
                    "Content-Type": "application/json",
                },
                json={"emitterId": emitterId, "eventId": eventId},
            )
            response.raise_for_status()
            return response.json()

    # Event system - Authorizer

    async def getPendingRequests(self):
        async with httpx.AsyncClient() as client:
            response = await client.get(
                f"{self._scleraUrl}/events/pending",
                headers={"Authorization": self._basic_auth()},
            )
            response.raise_for_status()
            return response.json()

    async def approveSubscription(self, subscriptionId):
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{self._scleraUrl}/events/approve",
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
                f"{self._scleraUrl}/events/reject",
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
                f"{self._scleraUrl}/events/revoke",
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
                f"{self._scleraUrl}/events/subscriptions",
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
        """
        Call from your HTTP framework with the parsed body dict.

        When webhookSigningSecret was set on this App, raw_body and headers
        are required and the signature is verified before executing the action.

        Example (FastAPI):
            @app.post("/webhook")
            async def webhook(request: Request):
                raw = await request.body()
                body = json.loads(raw)
                return await sclera_app.handle_webhook(body, raw_body=raw, headers=dict(request.headers))
        """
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
                self._emit("events/subscriptionRevoked", data)
                return {"ok": True}
            if type_ == "events/subscriptionRejected":
                self._emit("events/subscriptionRejected", data)
                return {"ok": True}
            if type_ == "actions/plsExec":
                action_name = data.get("action")
                parameters = data.get("parameters", {})
                caller = data.get("caller")
                action = self._actions.get(action_name)
                try:
                    if not action:
                        raise ValueError(f"Unknown action: {action_name}")
                    return await action.exec(parameters, caller)
                except Exception as exc:
                    return {"error": {"message": str(exc)}}
            return {"ok": True}

        action_name = body.get("action")
        parameters = body.get("parameters", {})
        caller = body.get("caller")

        action = self._actions.get(action_name)
        if not action:
            raise ValueError(f"Unknown action: {action_name}")

        return await action.exec(parameters, caller)

    # SDK event emitter

    def on(self, event, handler):
        self._event_handlers.setdefault(event, []).append(handler)
        return self

    def _emit(self, event, *args):
        for handler in self._event_handlers.get(event, []):
            handler(*args)

    # Internal crypto helpers

    async def _send_auth_grant(self, listener_client_id, listener_pub_key, event_id, subscription_id=None):
        if not listener_client_id or not listener_pub_key or not event_id:
            return

        channel_key = self._emitter_channel_keys.get(event_id)
        if not channel_key:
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

        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{self._scleraUrl}/events/authGrant",
                headers={
                    "Authorization": self._basic_auth(),
                    "Content-Type": "application/json",
                },
                json={
                    "targetListenerClientId": listener_client_id,
                    "subscriptionId": subscription_id,
                    "eventId": event_id,
                    "encryptedKey": base64.b64encode(ciphertext).decode("ascii"),
                    "iv": base64.b64encode(iv).decode("ascii"),
                    "authTag": base64.b64encode(auth_tag).decode("ascii"),
                    "emitterPubKey": base64.b64encode(
                        ephemeral.public_key().public_bytes(
                            Encoding.X962, PublicFormat.UncompressedPoint
                        )
                    ).decode("ascii"),
                },
            )
            response.raise_for_status()

    def _handle_sub_granted(self, data):
        listener_client_id = data.get("listenerClientId")
        listener_pub_key = data.get("listenerPubKey")
        event_id = data.get("eventId")
        subscription_id = data.get("subscriptionId")
        try:
            import asyncio

            asyncio.create_task(
                self._send_auth_grant(listener_client_id, listener_pub_key, event_id, subscription_id)
            )
        except RuntimeError:
            pass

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

    @staticmethod
    def verify_webhook_signature(
        raw_body: "bytes | str",
        headers: dict,
        signing_secret: str,
        tolerance_seconds: int = 300,
    ) -> None:
        """
        Verifies a Sclera webhook signature.
        Raises WebhookSignatureError on failure; returns None on success.

        Headers are matched case-insensitively.

        Args:
            raw_body:         Raw request body (bytes or str).
            headers:          Request headers dict (case-insensitive lookup is performed).
            signing_secret:   Plain-text webhook signing secret (SCLERA_WEBHOOK_SIGNING_SECRET).
            tolerance_seconds: Maximum clock skew tolerated in seconds (default: 300).
        """
        # Normalise headers to lowercase for case-insensitive access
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
        token = base64.b64encode(
            f"{self._clientId}:{self._clientSecret}".encode()
        ).decode()
        return f"Basic {token}"
