from sclera.client import ScleraClient


def _client():
    return ScleraClient(configPath="__nonexistent_config__.json")


def test_client_defaults_disconnected():
    client = _client()
    assert client.connected is False
    assert client.status == "disconnected"


def test_client_set_unauthorized_local_only_without_sync():
    client = _client()
    client.setUnauthorized(True, {"message": "Hub revoked", "sync": False})
    assert client.unauthorized is True
    assert client.statusValue == "unauthorized"
    assert client.statusMessage == "Hub revoked"
    # Still disconnected (no live WS session), so computed status stays disconnected.
    assert client.status == "disconnected"


def test_client_unauthorized_wins_over_degraded():
    client = _client()
    client.setDegraded(True, {"message": "Slow", "sync": False})
    client.setUnauthorized(True, {"message": "Revoked", "sync": False})
    assert client.statusValue == "unauthorized"
    client.setUnauthorized(False, {"sync": False})
    assert client.statusValue == "degraded"
