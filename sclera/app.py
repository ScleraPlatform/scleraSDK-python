import base64
import hashlib
import hmac
import time
import httpx


class WebhookSignatureError(Exception):
    """Raised when a Sclera webhook signature cannot be verified."""


class App:
    def __init__(
        self,
        clientId,
        clientSecret,
        scleraUrl="http://localhost:3000",
        webhookSigningSecret=None,
    ):
        self._clientId = clientId
        self._clientSecret = clientSecret
        self._scleraUrl = scleraUrl
        self._webhookSigningSecret = webhookSigningSecret
        self._actions = {}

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

        action_name = body.get("action")
        parameters = body.get("parameters", {})
        caller = body.get("caller")

        action = self._actions.get(action_name)
        if not action:
            raise ValueError(f"Unknown action: {action_name}")

        return await action.exec(parameters, caller)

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
