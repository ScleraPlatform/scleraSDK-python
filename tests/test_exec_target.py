import pytest

from sclera.exec_target import (
    EXECUTE_ON,
    ON_UNAVAILABLE,
    is_special_execute_on,
    is_connection_id_target,
    validate_execute_on,
    validate_on_unavailable,
    build_action_ref,
    parse_action_ref,
    resolve_node_exec_target,
)


# ── is_special_execute_on / is_connection_id_target ─────────────────────

def test_is_special_execute_on():
    assert is_special_execute_on("random") is True
    assert is_special_execute_on("all") is True
    assert is_special_execute_on("none") is True
    assert is_special_execute_on("hubA:obs@page1") is False
    assert is_special_execute_on("") is False
    assert is_special_execute_on(None) is False


def test_is_connection_id_target():
    assert is_connection_id_target("hubA:obs@page1") is True
    assert is_connection_id_target("random") is False
    assert is_connection_id_target("") is False
    assert is_connection_id_target(None) is False


# ── validation ────────────────────────────────────────────────────────────

def test_validate_execute_on():
    assert validate_execute_on("random") == (True, None)
    assert validate_execute_on("hubA:obs@page1") == (True, None)
    ok, err = validate_execute_on("")
    assert ok is False and err
    ok, err = validate_execute_on(None)
    assert ok is False and err


def test_validate_on_unavailable():
    assert validate_on_unavailable("skip") == (True, None)
    assert validate_on_unavailable("error") == (True, None)
    ok, err = validate_on_unavailable("ignore")
    assert ok is False and err


# ── action refs ───────────────────────────────────────────────────────────

def test_build_action_ref_joins_action_and_connection():
    assert build_action_ref("setScene", "hubA:obs@page1") == "setScene@hubA:obs@page1"


def test_build_action_ref_rejects_strategy_values():
    for value in ("random", "all", "none", ""):
        with pytest.raises(ValueError):
            build_action_ref("setScene", value)


def test_parse_action_ref_splits_action_and_connection():
    assert parse_action_ref("setScene@hubA:obs@page1") == ("setScene", "hubA:obs@page1")


def test_parse_action_ref_bare_action_name_has_none_connection():
    assert parse_action_ref("setScene") == ("setScene", None)


def test_parse_action_ref_rejects_empty():
    with pytest.raises(ValueError):
        parse_action_ref("")


# ── resolve_node_exec_target ────────────────────────────────────────────

def test_resolve_node_exec_target_node_value_wins():
    result = resolve_node_exec_target(
        {"executeOn": "all", "executeOnFallback": "hubB", "onUnavailable": "error"},
        {"executeOn": "random", "executeOnFallback": "none", "onUnavailable": "skip"},
    )
    assert result == {"executeOn": "all", "executeOnFallback": "hubB", "onUnavailable": "error"}


def test_resolve_node_exec_target_legacy_connection_id_used_as_execute_on():
    result = resolve_node_exec_target({"connectionId": "hubA:obs@page1"}, {})
    assert result["executeOn"] == "hubA:obs@page1"


def test_resolve_node_exec_target_falls_back_to_flow_defaults_then_poisonete_defaults():
    assert resolve_node_exec_target({}, {"executeOn": "all"}) == {
        "executeOn": "all",
        "executeOnFallback": EXECUTE_ON["NONE"],
        "onUnavailable": ON_UNAVAILABLE["SKIP"],
    }
    assert resolve_node_exec_target({}, {}) == {
        "executeOn": EXECUTE_ON["RANDOM"],
        "executeOnFallback": EXECUTE_ON["NONE"],
        "onUnavailable": ON_UNAVAILABLE["SKIP"],
    }
