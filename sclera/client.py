import asyncio
import hashlib
import json
import os
import secrets
import uuid

import websockets


class ScleraClient:
    def __init__(self, url="ws://localhost:3000/ws", configPath=None):
        self._url = url
        self._ws = None
        self._actions = {}
        self._pending = {}
        self._config = {}
        self._configPath = configPath
        self._event_handlers = {}
        self._listen_task = None

        if configPath:
            self._loadConfig()

    # Connection lifecycle

    async def connect(self):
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
                self._config["deviceId"] = status.get("deviceId")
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

                if type_ == "actions/plsExec":
                    await self._handlePlsExec(data, message_id)
                else:
                    self._emit("message", msg)
        except websockets.ConnectionClosed:
            self._emit("disconnected")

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
        with open(self._configPath, "w") as f:
            json.dump(self._config, f, indent=2)
