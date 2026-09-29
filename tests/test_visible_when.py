import pytest

from sclera.action import Action
from sclera.action_parameter import ActionParameter
from sclera.visible_when import (
    VISIBLE_WHEN_OPERATORS,
    assert_valid_visible_when_condition,
    collect_visible_when_param_refs,
    assert_valid_visible_when_references,
)


# ── ActionParameter.setVisibleWhen / export() ───────────────────────────────

def test_action_parameter_set_visible_when_round_trips_through_export():
    p = (
        ActionParameter("replyTo")
        .setName("Reply to")
        .setType("string")
        .setVisibleWhen({"param": "isReply", "op": "truthy"})
    )

    assert p.visibleWhen == {"param": "isReply", "op": "truthy"}
    assert p.export()["visibleWhen"] == {"param": "isReply", "op": "truthy"}


def test_action_parameter_export_omits_visible_when_when_never_set():
    p = ActionParameter("x").setName("X").setType("string")
    assert "visibleWhen" not in p.export()


@pytest.mark.parametrize(
    "condition",
    [
        {"all": [{"param": "a", "op": "truthy"}, {"param": "b", "op": "eq", "value": 1}]},
        {"any": [{"param": "a", "op": "truthy"}, {"param": "b", "op": "eq", "value": 1}]},
        {"not": {"param": "a", "op": "truthy"}},
    ],
)
def test_action_parameter_set_visible_when_accepts_combinators(condition):
    p = ActionParameter("x").setName("X").setVisibleWhen(condition)
    assert p.export()["visibleWhen"] == condition


@pytest.mark.parametrize("bad", ["nope", None, [{"param": "a", "op": "truthy"}]])
def test_action_parameter_set_visible_when_rejects_non_object(bad):
    p = ActionParameter("x").setName("X")
    with pytest.raises(ValueError, match="must be an object"):
        p.setVisibleWhen(bad)


def test_action_parameter_set_visible_when_rejects_unknown_operators():
    p = ActionParameter("x").setName("X")
    with pytest.raises(ValueError, match="op must be one of"):
        p.setVisibleWhen({"param": "a", "op": "startsWith", "value": "x"})


def test_action_parameter_set_visible_when_rejects_missing_or_empty_param():
    p = ActionParameter("x").setName("X")
    with pytest.raises(ValueError, match="param must be a non-empty string"):
        p.setVisibleWhen({"op": "truthy"})
    with pytest.raises(ValueError, match="param must be a non-empty string"):
        p.setVisibleWhen({"param": "", "op": "truthy"})


@pytest.mark.parametrize("op", ["truthy", "connected", "notConnected"])
def test_action_parameter_set_visible_when_rejects_value_on_unary_operators(op):
    p = ActionParameter("x").setName("X")
    with pytest.raises(ValueError, match=f'value is not allowed with op "{op}"'):
        p.setVisibleWhen({"param": "a", "op": op, "value": True})


@pytest.mark.parametrize("op", ["eq", "neq", "gt", "gte", "lt", "lte"])
def test_action_parameter_set_visible_when_requires_value_for_comparison_operators(op):
    p = ActionParameter("x").setName("X")
    with pytest.raises(ValueError, match=f'value is required for op "{op}"'):
        p.setVisibleWhen({"param": "a", "op": op})


def test_action_parameter_set_visible_when_requires_non_empty_array_for_in_nin():
    p = ActionParameter("x").setName("X")
    with pytest.raises(ValueError, match="must be a non-empty array"):
        p.setVisibleWhen({"param": "a", "op": "in", "value": "x"})
    with pytest.raises(ValueError, match="must be a non-empty array"):
        p.setVisibleWhen({"param": "a", "op": "in", "value": []})
    p.setVisibleWhen({"param": "a", "op": "nin", "value": [1, 2]})
    assert p.export()["visibleWhen"] == {"param": "a", "op": "nin", "value": [1, 2]}


def test_action_parameter_set_visible_when_requires_non_empty_string_for_source_type():
    p = ActionParameter("x").setName("X")
    with pytest.raises(ValueError, match="must be a non-empty string"):
        p.setVisibleWhen({"param": "a", "op": "sourceType"})
    p.setVisibleWhen({"param": "a", "op": "sourceType", "value": "string"})
    assert p.export()["visibleWhen"]["value"] == "string"


def test_action_parameter_set_visible_when_rejects_unexpected_keys_on_leaf():
    p = ActionParameter("x").setName("X")
    with pytest.raises(ValueError, match="unexpected key"):
        p.setVisibleWhen({"param": "a", "op": "truthy", "extra": 1})


def test_action_parameter_set_visible_when_rejects_mixing_combinators():
    p = ActionParameter("x").setName("X")
    with pytest.raises(ValueError, match="only one of all/any/not"):
        p.setVisibleWhen(
            {"all": [{"param": "a", "op": "truthy"}], "any": [{"param": "b", "op": "truthy"}]}
        )


def test_action_parameter_set_visible_when_rejects_combinator_with_extra_keys():
    p = ActionParameter("x").setName("X")
    with pytest.raises(ValueError, match="cannot be combined with other keys"):
        p.setVisibleWhen({"all": [{"param": "a", "op": "truthy"}], "param": "b"})


@pytest.mark.parametrize("key", ["all", "any"])
def test_action_parameter_set_visible_when_rejects_empty_combinator_array(key):
    p = ActionParameter("x").setName("X")
    with pytest.raises(ValueError, match="non-empty array of conditions"):
        p.setVisibleWhen({key: []})


def test_visible_when_operators_match_the_documented_set():
    assert sorted(VISIBLE_WHEN_OPERATORS) == sorted(
        [
            "connected",
            "eq",
            "gt",
            "gte",
            "in",
            "lt",
            "lte",
            "neq",
            "nin",
            "notConnected",
            "sourceType",
            "truthy",
        ]
    )


# ── collect_visible_when_param_refs ─────────────────────────────────────────

def test_collect_visible_when_param_refs_walks_all_any_not_and_leaves():
    refs = collect_visible_when_param_refs(
        {
            "all": [
                {"param": "a", "op": "truthy"},
                {
                    "any": [
                        {"param": "b", "op": "eq", "value": 1},
                        {"not": {"param": "c", "op": "truthy"}},
                    ]
                },
            ]
        }
    )
    assert sorted(refs) == ["a", "b", "c"]


# ── Action: cross-parameter reference validation ────────────────────────────

def test_action_export_accepts_visible_when_referencing_sibling_parameter():
    action = (
        Action("sendMessage")
        .setName("Send message")
        .addParameter(ActionParameter("isReply").setName("Is reply").setType("boolean"))
        .addParameter(
            ActionParameter("replyTo")
            .setName("Reply to")
            .setType("string")
            .setVisibleWhen({"param": "isReply", "op": "truthy"})
        )
    )

    exported = action.export()
    assert exported["parameters"][1]["visibleWhen"] == {"param": "isReply", "op": "truthy"}


def test_action_export_rejects_visible_when_referencing_unknown_parameter():
    action = (
        Action("sendMessage")
        .setName("Send message")
        .addParameter(
            ActionParameter("replyTo")
            .setName("Reply to")
            .setType("string")
            .setVisibleWhen({"param": "isReply", "op": "truthy"})
        )
    )

    with pytest.raises(ValueError, match='references unknown parameter "isReply"'):
        action.export()


def test_action_export_rejects_visible_when_referencing_itself():
    action = (
        Action("sendMessage")
        .setName("Send message")
        .addParameter(
            ActionParameter("replyTo")
            .setName("Reply to")
            .setType("string")
            .setVisibleWhen({"param": "replyTo", "op": "truthy"})
        )
    )

    with pytest.raises(ValueError, match="cannot reference itself"):
        action.export()


def test_assert_valid_visible_when_references_is_noop_when_nothing_declares_it():
    assert_valid_visible_when_references([{"id": "a"}, {"id": "b"}], 'Action "x"')


def test_assert_valid_visible_when_condition_exported_for_direct_use():
    assert_valid_visible_when_condition({"param": "a", "op": "truthy"}, "test")
