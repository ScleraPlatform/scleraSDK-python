import asyncio
import base64
import hashlib
import json
import os
import secrets
import uuid

import websockets
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat


class ScleraClient:
    def __init__(self, url="wss://apisclera.darye.dev/ws", configPath="./sclera-client.json"):
        self._url = url
        self._ws = None
        self._actions = {}
        self._pending = {}
        self._config = {}
        self._configPath = configPath
        self._event_handlers = {}
        self._listen_task = None

        self._ecdh_private = None
        self._emitter_channel_keys = {}
        self._channel_keys = {}
        self._event_callbacks = {}

        if configPath:
            self._loadConfig()

    # Connection lifecycle

    async def connect(self):
        self._ecdh_private = ec.generate_private_key(ec.SECP256R1())
        self._channel_keys = {}
        self._ws = await websockets.connect(self._url)
        self._listen_task = asyncio.create_task(self._listenLoop())
        self._emit("connected")

    async def close(self):
        if self._listen_task:
            self._listen_task.cancel()
        if self._ws:
            await self._ws.close()

    # Auth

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
            self._emit("loggedIn", response)
            return response
        raise RuntimeError(response.get("message", "Login failed") if response else "Login failed")

    # Pairing

    async def pair(self, deviceName="Sclera Client", deviceType="desktop", requestedPermissions=None):
        if requestedPermissions is None:
            requestedPermissions = []
            
        secret = secrets.token_hex(32)
        hash_hex = hashlib.sha256(secret.encode()).hexdigest()

        link = await self.sendAndWaitForResponse("link", {
            "deviceName": deviceName,
            "deviceType": deviceType,
            "verificationHash": hash_hex,
            "requestedPermissions": requestedPermissions,
        })

        device_id = link["deviceId"]
        user_code = link["userCode"]
        self._emit("pairingStarted", {"userCode": user_code, "expiresIn": link.get("expiresIn")})

        while True:
            await asyncio.sleep(3)
            status = await self.sendAndWaitForResponse("link/status", {
                "deviceId": device_id,
                "verificationSecret": secret,
            })
            if status.get("status") == "PAIRED":
                self._config["clientSecret"] = status["clientSecret"]
                self._config["deviceId"] = device_id
                if self._configPath:
                    self._saveConfig()
                self._emit("paired", status)
                return status

    # Actions

    def registerActions(self, actions):
        for action in actions:
            self._actions[action.id] = action
        self._send("actions/setList", {"actions": [a.export() for a in actions]})

    async def getActions(self):
        return await self.sendAndWaitForResponse("actions/getList", {})

    async def execAction(self, actionId, parameters=None, timeout=10000):
        return await self.sendAndWaitForResponse("actions/exec", {
            "actions": [{"action": actionId, "parameters": parameters or {}, "timeout": timeout}],
        }, timeout)

    async def getUser(self):
        return await self.sendAndWaitForResponse("users/me", {})

    async def getScopes(self):
        user = await self.getUser()
        if user:
            return user.get("clientPermissions") or user.get("oauthScopes") or []
        return []

    # Event system - Emitter

    async def registerEvents(self, events):
        for event in events:
            if event.id not in self._emitter_channel_keys:
                self._emitter_channel_keys[event.id] = secrets.token_bytes(32)
            event._bindClient(self)

        response = await self.sendAndWaitForResponse("events/setList", {
            "events": [e.export() for e in events],
        })

        listeners = response.get("listeners", []) if isinstance(response, dict) else []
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

        return await self.sendAndWaitForResponse("events/emit", {
            "eventId": eventId,
            "encryptedPayload": base64.b64encode(ciphertext).decode("ascii"),
            "iv": base64.b64encode(iv).decode("ascii"),
            "authTag": base64.b64encode(auth_tag).decode("ascii"),
            "targetListenerIds": targetListenerIds,
            "targetUserIds": targetUserIds,
        })

    # Event system - Listener

    async def subscribeToEvent(self, emitterId, eventId, handler):
        if not self._ecdh_private:
            raise RuntimeError("Not connected. Call connect() first.")
        listener_pub = self._ecdh_private.public_key().public_bytes(
            Encoding.X962, PublicFormat.UncompressedPoint
        )
        self._event_callbacks[f"{emitterId}:{eventId}"] = handler
        return await self.sendAndWaitForResponse("events/subscribe", {
            "emitterId": emitterId,
            "eventId": eventId,
            "listenerPubKey": base64.b64encode(listener_pub).decode("ascii"),
        })

    async def unsubscribeFromEvent(self, emitterId, eventId):
        self._channel_keys.pop(f"{emitterId}:{eventId}", None)
        self._event_callbacks.pop(f"{emitterId}:{eventId}", None)
        return await self.sendAndWaitForResponse("events/unsubscribe", {
            "emitterId": emitterId,
            "eventId": eventId,
        })

    # Event system - Authorizer

    async def getPendingRequests(self):
        return await self.sendAndWaitForResponse("events/getPendingRequests", {})

    async def approveSubscription(self, subscriptionId):
        return await self.sendAndWaitForResponse("events/approve", {"subscriptionId": subscriptionId})

    async def rejectSubscription(self, subscriptionId):
        return await self.sendAndWaitForResponse("events/reject", {"subscriptionId": subscriptionId})

    async def revokeSubscription(self, listenerClientId, eventId, emitterId):
        return await self.sendAndWaitForResponse("events/revokeSubscription", {
            "listenerClientId": listenerClientId,
            "eventId": eventId,
            "emitterId": emitterId,
        })

    async def getEventList(self):
        return await self.sendAndWaitForResponse("events/getList", {})

    async def getSubscriptions(self):
        return await self.sendAndWaitForResponse("events/getSubscriptions", {})

    # Messaging

    def _send(self, type, data=None):
        msg = {"type": type}
        if data is not None:
            msg["data"] = data
        asyncio.ensure_future(self._ws.send(json.dumps(msg)))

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

    # Events

    def on(self, event, handler):
        self._event_handlers.setdefault(event, []).append(handler)
        return self

    def _emit(self, event, *args):
        for handler in self._event_handlers.get(event, []):
            handler(*args)

    # Internal message router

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
                elif type_ == "events/authGrant":
                    self._handle_auth_grant(data)
                elif type_ == "events/incoming":
                    self._handle_incoming(data)
                elif type_ == "events/subRequest":
                    self._emit("events/subRequest", data)
                elif type_ == "events/subscriptionRevoked":
                    self._channel_keys.pop(f"{data.get('emitterId')}:{data.get('eventId')}", None)
                    self._event_callbacks.pop(f"{data.get('emitterId')}:{data.get('eventId')}", None)
                    self._emit("events/subscriptionRevoked", data)
                elif type_ == "events/subscriptionRejected":
                    self._emit("events/subscriptionRejected", data)
                elif type_ == "actions/plsExec":
                    await self._handlePlsExec(data, message_id)
                else:
                    self._emit("message", msg)
        except websockets.ConnectionClosed:
            self._emit("disconnected")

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

        await self.sendAndWaitForResponse("events/authGrant", {
            "targetListenerClientId": listener_client_id,
            "subscriptionId": subscription_id,
            "eventId": event_id,
            "encryptedKey": base64.b64encode(ciphertext).decode("ascii"),
            "iv": base64.b64encode(iv).decode("ascii"),
            "authTag": base64.b64encode(auth_tag).decode("ascii"),
            "emitterPubKey": base64.b64encode(
                ephemeral.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
            ).decode("ascii"),
        })

    async def _handle_sub_granted(self, data):
        await self._send_auth_grant(
            data.get("listenerClientId"),
            data.get("listenerPubKey"),
            data.get("eventId"),
            data.get("subscriptionId"),
        )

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

    async def _handlePlsExec(self, data, message_id):
        action_name = data.get("actionName")
        parameters = data.get("parameters", {})
        caller = data.get("caller")
        action = self._actions.get(action_name)

        try:
            if not action:
                raise RuntimeError(f"Unknown action: {action_name}")
            result = await action.exec(parameters, caller)
            await self._ws.send(json.dumps({
                "type": "actions/plsExec", "data": result, "messageId": message_id,
            }))
        except Exception as e:
            await self._ws.send(json.dumps({
                "type": "actions/plsExec",
                "error": {"message": str(e)},
                "messageId": message_id,
            }))

    # Config persistence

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
        os.path.abspath(self._configPath)
        with open(self._configPath, "w") as f:
            json.dump(self._config, f, indent=2)
