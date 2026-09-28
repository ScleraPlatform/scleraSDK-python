from sclera.subdevice import Subdevice


def test_defaults_to_connected():
    sd = Subdevice(name="Lamp")
    assert sd.connected is True
    assert sd.unauthorized is False
    assert sd.degraded is False
    assert sd.status == "connected"
    assert sd.statusValue is None
    assert sd.statusMessage is None


def test_set_unauthorized_sets_status_and_message():
    sd = Subdevice(name="Lamp")
    sd.setUnauthorized(True, {"message": "Token expired", "sync": False})
    assert sd.unauthorized is True
    assert sd.status == "unauthorized"
    assert sd.statusValue == "unauthorized"
    assert sd.statusMessage == "Token expired"


def test_set_degraded_sets_status_and_message():
    sd = Subdevice(name="Lamp")
    sd.setDegraded(True, {"message": "Rate limited", "sync": False})
    assert sd.degraded is True
    assert sd.status == "degraded"
    assert sd.statusMessage == "Rate limited"


def test_unauthorized_wins_over_degraded():
    sd = Subdevice(name="Lamp")
    sd.setDegraded(True, {"message": "Rate limited", "sync": False})
    sd.setUnauthorized(True, {"message": "Token expired", "sync": False})
    assert sd.status == "unauthorized"
    assert sd.statusMessage == "Token expired"
    sd.setUnauthorized(False, {"sync": False})
    assert sd.status == "degraded"
    assert sd.statusMessage == "Rate limited"


def test_disconnected_always_wins():
    sd = Subdevice(name="Lamp")
    sd.setUnauthorized(True, {"message": "Token expired", "sync": False})
    sd.setConnected(False, {"sync": False})
    assert sd.status == "disconnected"


def test_export_omits_status_fields_when_unset():
    sd = Subdevice(name="Lamp", externalId="lamp1")
    exported = sd.export()
    assert "status" not in exported
    assert "statusMessage" not in exported
    assert exported["connected"] is True


def test_export_includes_status_fields_once_set():
    sd = Subdevice(name="Lamp", externalId="lamp1")
    sd.setDegraded(True, {"message": "Rate limited", "sync": False})
    exported = sd.export()
    assert exported["status"] == "degraded"
    assert exported["statusMessage"] == "Rate limited"
