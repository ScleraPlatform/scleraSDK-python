"""Shared vocabulary for the per-node/per-flow execution target model (the
Poisonete strategy: a specific connectionId, "random", "all" or "none",
plus an executeOnFallback and an onUnavailable policy).

The flow graph itself is edited and stored by the node editor / Sclera
server (schema/flow.schema.json), not by this SDK. What a Python app
embedding this SDK needs (e.g. a Hub or Runner replaying a flow's
executeAction node with the shared execution engine mentioned in the
migration plan) is a single, tested place that knows the special values
from a literal connectionId, and can build the ``actionName@connectionId``
ref ``actions/exec`` expects.

See docs/PLAN_MIGRACION_PLUGINS_V2.md §5.2.
"""

EXECUTE_ON = {
    "RANDOM": "random",
    "ALL": "all",
    "NONE": "none",
}

ON_UNAVAILABLE = {
    "SKIP": "skip",
    "ERROR": "error",
}

_SPECIAL_EXECUTE_ON_VALUES = set(EXECUTE_ON.values())


def is_special_execute_on(value):
    """True when ``value`` is one of the special execution strategies
    ("random", "all", "none") rather than a literal connectionId."""
    return isinstance(value, str) and value in _SPECIAL_EXECUTE_ON_VALUES


def is_connection_id_target(value):
    """True when ``value`` is a literal connectionId (anything that isn't
    one of the special strategies and isn't empty)."""
    return isinstance(value, str) and len(value) > 0 and not is_special_execute_on(value)


def validate_execute_on(value, label="executeOn"):
    """Validates a raw executeOn/executeOnFallback value: must be a
    non-empty string (either a special strategy or a literal connectionId).
    Returns ``(True, None)`` or ``(False, error_message)``."""
    if not isinstance(value, str) or len(value) == 0:
        return False, f"{label} must be a non-empty string"
    return True, None


def validate_on_unavailable(value):
    """Validates a raw onUnavailable value. Returns ``(True, None)`` or
    ``(False, error_message)``."""
    values = list(ON_UNAVAILABLE.values())
    if value not in values:
        return False, f"onUnavailable must be one of: {', '.join(values)}"
    return True, None


def build_action_ref(action_id, connection_id):
    """Builds the ``actionName@connectionId`` ref used by ``actions/exec``
    for a literal connectionId target. Raises for "random"/"all"/"none":
    those strategies are resolved server-side (lib/execTarget.js in the
    Sclera server), not by a single call, since they may fan out to zero,
    one, or many connections."""
    if not action_id:
        raise ValueError("build_action_ref: action_id is required")
    if not is_connection_id_target(connection_id):
        raise ValueError(
            "build_action_ref: connection_id must be a literal connection id, "
            f"got {connection_id!r}. \"random\"/\"all\"/\"none\" are resolved "
            "server-side and can't be sent as a single actions/exec ref."
        )
    return f"{action_id}@{connection_id}"


def parse_action_ref(ref):
    """Parses an ``actionName@connectionId`` ref (or a bare ``actionName``,
    whose connectionId is implicit: the caller's own connection). Returns
    ``(action_id, connection_id_or_None)``."""
    if not isinstance(ref, str) or not ref:
        raise ValueError("parse_action_ref: ref must be a non-empty string")
    if "@" not in ref:
        return ref, None
    action_id, connection_id = ref.split("@", 1)
    return action_id, connection_id


def resolve_node_exec_target(node=None, flow_defaults=None):
    """Resolves the effective executeOn/executeOnFallback/onUnavailable for
    an executeAction flow node, applying the same precedence as the Sclera
    flow engine (lib/nodeTypes.js#executeAction): node value, legacy
    ``connectionId`` (executeOn only), flow-level default, then the
    Poisonete defaults (random / none / skip).

    ``node`` and ``flow_defaults`` accept keys ``executeOn``,
    ``executeOnFallback``, ``onUnavailable`` (and ``connectionId`` on
    ``node``)."""
    node = node or {}
    flow_defaults = flow_defaults or {}

    execute_on = (
        node.get("executeOn")
        or node.get("connectionId")
        or flow_defaults.get("executeOn")
        or EXECUTE_ON["RANDOM"]
    )
    execute_on_fallback = node.get("executeOnFallback")
    if execute_on_fallback is None:
        execute_on_fallback = flow_defaults.get("executeOnFallback")
    if execute_on_fallback is None:
        execute_on_fallback = EXECUTE_ON["NONE"]
    on_unavailable = (
        node.get("onUnavailable")
        or flow_defaults.get("onUnavailable")
        or ON_UNAVAILABLE["SKIP"]
    )

    return {
        "executeOn": execute_on,
        "executeOnFallback": execute_on_fallback,
        "onUnavailable": on_unavailable,
    }
