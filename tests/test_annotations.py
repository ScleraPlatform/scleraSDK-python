import pytest

from sclera.action import Action
from sclera.annotations import ANNOTATION_DEFAULTS, resolve_annotations


# ── Action.annotations ──────────────────────────────────────────────────

def test_action_annotations_is_none_when_never_set():
    action = Action("a").setName("A")
    assert action.annotations is None
    assert action.export() == {"id": "a", "name": "A"}


def test_action_set_annotations_stores_only_declared_keys_exported_as_is():
    action = Action("a").setName("A").setAnnotations({"readOnly": True})
    assert action.annotations == {"readOnly": True}
    assert action.export()["annotations"] == {"readOnly": True}


def test_action_set_annotations_accepts_all_three_keys():
    action = (
        Action("a")
        .setName("A")
        .setAnnotations({"readOnly": True, "destructive": False, "idempotent": True})
    )
    assert action.annotations == {"readOnly": True, "destructive": False, "idempotent": True}


def test_action_constructor_accepts_annotations_option():
    action = Action({"id": "a", "name": "A", "annotations": {"destructive": False}})
    assert action.annotations == {"destructive": False}


def test_action_set_annotations_rejects_unknown_keys():
    action = Action("a").setName("A")
    with pytest.raises(ValueError, match='unknown annotation "costly"'):
        action.setAnnotations({"costly": True})


def test_action_set_annotations_rejects_non_bool_values():
    action = Action("a").setName("A")
    with pytest.raises(ValueError, match="must be a bool"):
        action.setAnnotations({"readOnly": "yes"})


def test_action_set_annotations_rejects_non_dict_input():
    action = Action("a").setName("A")
    with pytest.raises(ValueError, match="must be a dict"):
        action.setAnnotations("readOnly")
    with pytest.raises(ValueError, match="must be a dict"):
        action.setAnnotations(["readOnly"])


def test_action_set_annotations_none_clears_previous():
    action = Action("a").setName("A").setAnnotations({"readOnly": True})
    action.setAnnotations(None)
    assert action.annotations is None
    assert "annotations" not in action.export()


def test_action_effective_annotations_applies_conservative_defaults():
    action = Action("a").setName("A")
    assert action.effectiveAnnotations == ANNOTATION_DEFAULTS

    action.setAnnotations({"readOnly": True, "idempotent": True})
    assert action.effectiveAnnotations == {
        "readOnly": True,
        "destructive": True,  # not declared -> conservative default
        "idempotent": True,
    }


# ── resolve_annotations / ANNOTATION_DEFAULTS ───────────────────────────

def test_annotation_defaults_is_the_conservative_case():
    assert ANNOTATION_DEFAULTS == {
        "readOnly": False,
        "destructive": True,
        "idempotent": False,
    }


def test_resolve_annotations_none_returns_defaults():
    assert resolve_annotations(None) == ANNOTATION_DEFAULTS


def test_resolve_annotations_merges_partial_over_defaults():
    assert resolve_annotations({"readOnly": True}) == {
        "readOnly": True,
        "destructive": True,
        "idempotent": False,
    }
