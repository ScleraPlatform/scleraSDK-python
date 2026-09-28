import pytest

from sclera.action import Action
from sclera.action_parameter import ActionParameter
from sclera.action_output import ActionOutput
from sclera.event import Event
from sclera.event_payload_variable import EventPayloadVariable
from sclera.event_parameter import EventParameter
from sclera.subdevice import Subdevice


# ── Action ───────────────────────────────────────────────────────────────

def test_action_set_translations_round_trip_through_export():
    action = (
        Action("toggleLight")
        .setName("Toggle light")
        .setDescription("Turns the light on or off")
        .addParameter(ActionParameter("on").setName("On").setType("boolean"))
        .addOutput(ActionOutput("ok").setName("Result").setType("boolean"))
    )

    action.setDefaultLocale("en")
    action.setTranslations({
        "es": {
            "name": "Encender/apagar luz",
            "description": "Enciende o apaga la luz",
            "parameters": {"on": {"name": "Encendido"}},
            "outputs": {"ok": {"name": "Resultado"}},
        },
    })
    action.addTranslation("pt-BR", {"name": "Ligar/desligar luz"})

    exported = action.export()
    assert exported["defaultLocale"] == "en"
    assert exported["i18n"]["es"]["name"] == "Encender/apagar luz"
    assert exported["i18n"]["es"]["parameters"]["on"]["name"] == "Encendido"
    assert exported["i18n"]["pt-BR"]["name"] == "Ligar/desligar luz"


def test_action_export_omits_i18n_when_never_set():
    action = Action("a").setName("A")
    exported = action.export()
    assert "i18n" not in exported
    assert "defaultLocale" not in exported


def test_action_set_translations_rejects_unknown_parameter_id():
    action = Action("a").setName("A").addParameter(ActionParameter("x").setName("X").setType("string"))
    with pytest.raises(ValueError):
        action.setTranslations({"es": {"parameters": {"bogus": {"name": "y"}}}})


def test_action_set_translations_rejects_invalid_locale_tag():
    action = Action("a").setName("A")
    with pytest.raises(ValueError):
        action.setTranslations({"not a locale": {"name": "y"}})


def test_action_set_default_locale_rejects_invalid_tag():
    action = Action("a").setName("A")
    with pytest.raises(ValueError):
        action.setDefaultLocale("english")


# ── Event ────────────────────────────────────────────────────────────────

def test_event_set_translations_covers_payload_parameters_enum_values():
    event = (
        Event("userJoined")
        .setName("User joined")
        .setPayloadVariables([EventPayloadVariable("userId").setName("User id").setType("string")])
        .setParameters([
            EventParameter("role").setName("Role").setType("enum").setEnumValues(["mod", "sub"]),
        ])
    )

    event.setTranslations({
        "es": {
            "name": "Usuario se unió",
            "payload": {"userId": {"name": "Id de usuario"}},
            "parameters": {"role": {"name": "Rol"}},
            "enumValues": {"role": {"mod": "Moderador", "sub": "Suscriptor"}},
        },
    })

    exported = event.export()
    assert exported["i18n"]["es"]["payload"]["userId"]["name"] == "Id de usuario"
    assert exported["i18n"]["es"]["enumValues"]["role"]["mod"] == "Moderador"


def test_event_set_translations_rejects_unknown_payload_field_id():
    event = Event("e").setName("E")
    with pytest.raises(ValueError):
        event.setTranslations({"es": {"payload": {"bogus": {"name": "x"}}}})


# ── Subdevice ────────────────────────────────────────────────────────────

def test_subdevice_set_translations_only_allows_name_description():
    sd = Subdevice(externalId="kitchen.lamp", name="Kitchen lamp")
    sd.setDefaultLocale("en")
    sd.setTranslations({"es": {"name": "Lámpara de cocina"}})
    exported = sd.export()
    assert exported["defaultLocale"] == "en"
    assert exported["i18n"]["es"]["name"] == "Lámpara de cocina"


def test_subdevice_set_translations_rejects_parameters_group():
    sd = Subdevice(externalId="kitchen.lamp", name="Kitchen lamp")
    with pytest.raises(ValueError):
        sd.setTranslations({"es": {"parameters": {"x": {"name": "y"}}}})


def test_subdevice_set_unauthorized_accepts_translated_status_message_map():
    sd = Subdevice(externalId="kitchen.lamp", name="Kitchen lamp")
    sd.setUnauthorized(True, {"message": {"en": "Token expired", "es": "Token caducado"}, "sync": False})
    assert sd.statusMessage["en"] == "Token expired"
    exported = sd.export()
    assert exported["statusMessage"]["es"] == "Token caducado"
