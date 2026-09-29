import pytest

from sclera.collection import Collection
from sclera.subdevice import Subdevice
from sclera.action import Action
from sclera.action_parameter import ActionParameter
from sclera.event import Event
from sclera.event_parameter import EventParameter


def test_set_populates_items_and_bumps_version():
    channels = Collection("channels", name="Canales")
    assert channels.version == 0
    channels.set(
        [
            {"id": "111", "name": "general", "kind": "text"},
            {"id": "222", "name": "clips", "kind": "text"},
        ],
        {"sync": False},
    )
    assert channels.version == 1
    assert len(channels.items) == 2


def test_upsert_adds_a_new_item_and_bumps_version():
    channels = Collection("channels")
    channels.set([{"id": "111", "name": "general"}], {"sync": False})
    channels.upsert({"id": "222", "name": "clips"}, {"sync": False})
    assert channels.version == 2
    assert [i["id"] for i in channels.items] == ["111", "222"]


def test_upsert_replaces_existing_item_in_place():
    channels = Collection("channels")
    channels.set(
        [{"id": "111", "name": "general"}, {"id": "222", "name": "clips"}],
        {"sync": False},
    )
    channels.upsert({"id": "111", "name": "general-renamed"}, {"sync": False})
    assert [i["id"] for i in channels.items] == ["111", "222"]
    assert channels.items[0]["name"] == "general-renamed"


def test_remove_deletes_by_key_and_is_noop_if_absent():
    channels = Collection("channels")
    channels.set(
        [{"id": "111", "name": "general"}, {"id": "222", "name": "clips"}],
        {"sync": False},
    )
    v = channels.version
    channels.remove("111", {"sync": False})
    assert [i["id"] for i in channels.items] == ["222"]
    assert channels.version == v + 1

    v2 = channels.version
    channels.remove("does-not-exist", {"sync": False})
    assert channels.version == v2  # no-op

    channels.remove({"id": "222"}, {"sync": False})
    assert channels.items == []


def test_rejects_duplicate_keys_in_set():
    channels = Collection("channels")
    with pytest.raises(ValueError):
        channels.set([{"id": "1"}, {"id": "1"}], {"sync": False})


def test_rejects_items_missing_the_key_field():
    channels = Collection("channels")
    with pytest.raises(ValueError):
        channels.set([{"name": "no id"}], {"sync": False})


def test_custom_key_field():
    roles = Collection("roles", key="roleId")
    roles.set([{"roleId": "9", "name": "Mods"}], {"sync": False})
    assert roles.items[0]["name"] == "Mods"


def test_enforces_1000_item_soft_limit():
    big = Collection("big")
    items = [{"id": str(i)} for i in range(1001)]
    with pytest.raises(ValueError, match="1000-item"):
        big.set(items, {"sync": False})


def test_export_shape_matches_collection_schema():
    channels = Collection(
        "channels",
        name="Canales",
        item_schema={"type": "object", "properties": {"id": {"type": "string"}}},
    )
    channels.set([{"id": "111", "name": "general"}], {"sync": False})
    exported = channels.export()
    assert exported["name"] == "Canales"
    assert exported["itemSchema"]
    assert exported["version"] == 1
    assert exported["items"] == [{"id": "111", "name": "general"}]


def test_rejects_invalid_id():
    with pytest.raises(ValueError):
        Collection("bad name!")


def test_subdevice_add_collection_appears_in_export():
    channels = Collection("channels")
    channels.set([{"id": "111", "name": "general"}], {"sync": False})

    sd = Subdevice(name="Discord · page1")
    sd.addCollection(channels, {"sync": False})

    exported = sd.export()
    assert "collections" in exported
    assert len(exported["collections"]["channels"]["items"]) == 1
    assert exported["collections"]["channels"]["version"] == 1


def test_subdevice_export_omits_collections_when_none_published():
    sd = Subdevice(name="Lamp")
    exported = sd.export()
    assert "collections" not in exported


def test_subdevice_mutating_bound_collection_notifies_subdevice_listeners():
    channels = Collection("channels")
    sd = Subdevice(name="Discord · page1")
    sd.addCollection(channels, {"sync": False})

    notified = []
    sd.onChange(lambda opts: notified.append(1))
    channels.upsert({"id": "1", "name": "general"})
    assert len(notified) == 1


def test_subdevice_remove_collection():
    channels = Collection("channels")
    sd = Subdevice(name="Discord · page1")
    sd.addCollection(channels, {"sync": False})
    assert sd.getCollection("channels") is not None
    sd.removeCollection("channels", {"sync": False})
    assert sd.getCollection("channels") is None


def test_action_parameter_options_from_alone_satisfies_enum_type():
    p = ActionParameter(
        {
            "id": "channel",
            "name": "Channel",
            "type": "enum",
            "optionsFrom": {"collection": "channels", "value": "id", "label": "name"},
        }
    )
    exported = p.export()
    assert exported["optionsFrom"] == {"collection": "channels", "value": "id", "label": "name"}
    assert "enumValues" not in exported


def test_action_parameter_enum_without_enum_values_or_options_from_raises():
    p = ActionParameter({"id": "channel", "name": "Channel", "type": "enum"})
    with pytest.raises(ValueError, match="requires enumValues or optionsFrom"):
        p.export()


def test_action_parameter_options_from_on_non_enum_raises():
    p = ActionParameter(
        {
            "id": "x",
            "name": "X",
            "type": "string",
            "optionsFrom": {"collection": "c", "value": "id", "label": "name"},
        }
    )
    with pytest.raises(ValueError, match="not of type enum"):
        p.export()


def test_action_parameter_enum_values_and_options_from_combine():
    p = ActionParameter(
        {
            "id": "channel",
            "name": "Channel",
            "type": "enum",
            "enumValues": [{"key": "Any", "value": "*"}],
            "optionsFrom": {"collection": "channels", "value": "id", "label": "name"},
        }
    )
    exported = p.export()
    assert exported["enumValues"] == [{"key": "Any", "value": "*"}]
    assert exported["optionsFrom"]


def test_action_end_to_end_export_includes_options_from():
    action = Action(
        {
            "id": "sendToChannel",
            "name": "Send to channel",
            "parameters": [
                ActionParameter(
                    {
                        "id": "channel",
                        "name": "Channel",
                        "type": "enum",
                        "optionsFrom": {"collection": "channels", "value": "id", "label": "name"},
                    }
                )
            ],
        }
    )
    exported = action.export()
    assert exported["parameters"][0]["optionsFrom"]["collection"] == "channels"


def test_event_parameter_options_from_exported_under_parameter_schema():
    event = Event(
        {
            "id": "onMessage",
            "name": "On message",
            "parameters": [
                EventParameter(
                    {
                        "id": "channel",
                        "name": "Channel",
                        "type": "enum",
                        "optionsFrom": {"collection": "channels", "value": "id", "label": "name"},
                    }
                )
            ],
        }
    )
    exported = event.export()
    assert exported["parameterSchema"]["properties"]["channel"]["optionsFrom"]["collection"] == "channels"


def test_event_parameter_enum_without_enum_values_or_options_from_raises():
    p = EventParameter({"id": "channel", "name": "Channel", "type": "enum"})
    with pytest.raises(ValueError, match="requires enumValues or optionsFrom"):
        p.export()
