import pytest

from sclera.action import Action


def test_action_hidden_omitted_when_never_set():
    action = Action("a").setName("A")
    assert action.hidden is None
    assert "hidden" not in action.export()


def test_action_set_hidden_true_is_exported():
    action = Action("a").setName("A").setHidden(True)
    assert action.hidden is True
    assert action.export()["hidden"] is True


def test_action_set_hidden_false_is_not_exported():
    action = Action("a").setName("A").setHidden(False)
    assert action.hidden is False
    assert "hidden" not in action.export()


def test_action_constructor_accepts_hidden():
    action = Action({"id": "a", "name": "A", "hidden": True})
    assert action.hidden is True
    assert action.export()["hidden"] is True


def test_action_set_hidden_rejects_non_bool():
    action = Action("a").setName("A")
    with pytest.raises(ValueError, match="must be a bool"):
        action.setHidden("yes")
