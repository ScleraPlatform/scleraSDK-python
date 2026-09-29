"""Generic declarative visibility condition for ActionParameter.

("una accion = una cosa": see docs/PLAN_MIGRACION_PLUGINS_V2.md #1.2.)
Evaluated by consumers (the flow editor) against the current values of
the *other* parameters of the same action/node.

A condition is either a leaf ``{param, op, value?}`` or a combinator
``{all: [condition, ...]}`` / ``{any: [condition, ...]}`` / ``{not: condition}``.
"""

VISIBLE_WHEN_VALUE_OPERATORS = (
    "eq",
    "neq",
    "in",
    "nin",
    "gt",
    "gte",
    "lt",
    "lte",
    "truthy",
)

VISIBLE_WHEN_STRUCTURAL_OPERATORS = (
    "connected",
    "notConnected",
    "sourceType",
)

VISIBLE_WHEN_OPERATORS = VISIBLE_WHEN_VALUE_OPERATORS + VISIBLE_WHEN_STRUCTURAL_OPERATORS

_NO_VALUE_OPERATORS = frozenset(("truthy", "connected", "notConnected"))
_ARRAY_VALUE_OPERATORS = frozenset(("in", "nin"))
_COMBINATOR_KEYS = frozenset(("all", "any", "not"))
_LEAF_KEYS = frozenset(("param", "op", "value"))


def _is_plain_dict(value):
    return isinstance(value, dict)


def assert_valid_visible_when_condition(condition, label, path="visibleWhen"):
    """Validates a visibleWhen condition tree, raising ``ValueError`` on the
    first problem found."""
    if not _is_plain_dict(condition):
        raise ValueError(f"{label}: {path} must be an object")

    combinator_keys = [k for k in condition.keys() if k in _COMBINATOR_KEYS]
    if len(combinator_keys) > 1:
        raise ValueError(f"{label}: {path} must use only one of all/any/not")

    if len(combinator_keys) == 1:
        key = combinator_keys[0]
        other_keys = [k for k in condition.keys() if k != key]
        if other_keys:
            raise ValueError(f"{label}: {path}.{key} cannot be combined with other keys")
        if key == "not":
            assert_valid_visible_when_condition(condition["not"], label, f"{path}.not")
            return
        items = condition[key]
        if not isinstance(items, list) or len(items) == 0:
            raise ValueError(f"{label}: {path}.{key} must be a non-empty array of conditions")
        for i, item in enumerate(items):
            assert_valid_visible_when_condition(item, label, f"{path}.{key}[{i}]")
        return

    param = condition.get("param")
    op = condition.get("op")
    if not isinstance(param, str) or len(param) == 0:
        raise ValueError(f"{label}: {path}.param must be a non-empty string")
    if op not in VISIBLE_WHEN_OPERATORS:
        raise ValueError(
            f"{label}: {path}.op must be one of: {', '.join(VISIBLE_WHEN_OPERATORS)}"
        )

    has_value = "value" in condition
    if op in _NO_VALUE_OPERATORS:
        if has_value:
            raise ValueError(f'{label}: {path}.value is not allowed with op "{op}"')
    elif op in _ARRAY_VALUE_OPERATORS:
        if not isinstance(condition.get("value"), list) or len(condition["value"]) == 0:
            raise ValueError(f'{label}: {path}.value must be a non-empty array for op "{op}"')
    elif op == "sourceType":
        if not isinstance(condition.get("value"), str) or len(condition["value"]) == 0:
            raise ValueError(
                f'{label}: {path}.value must be a non-empty string for op "sourceType"'
            )
    elif not has_value:
        raise ValueError(f'{label}: {path}.value is required for op "{op}"')

    extra_keys = [k for k in condition.keys() if k not in _LEAF_KEYS]
    if extra_keys:
        raise ValueError(f"{label}: {path} has unexpected key(s): {', '.join(extra_keys)}")


def collect_visible_when_param_refs(condition, out=None):
    """Collects every ``param`` id referenced anywhere in a visibleWhen tree."""
    if out is None:
        out = set()
    if not _is_plain_dict(condition):
        return out
    if isinstance(condition.get("all"), list):
        for c in condition["all"]:
            collect_visible_when_param_refs(c, out)
    elif isinstance(condition.get("any"), list):
        for c in condition["any"]:
            collect_visible_when_param_refs(c, out)
    elif condition.get("not") is not None:
        collect_visible_when_param_refs(condition["not"], out)
    elif isinstance(condition.get("param"), str):
        out.add(condition["param"])
    return out


def assert_valid_visible_when_references(exported_parameters, label):
    """Cross-checks every parameter's ``visibleWhen`` against the full
    parameter id set of the action: referenced params must exist among the
    siblings, and a parameter cannot reference itself."""
    ids = {p["id"] for p in exported_parameters}
    for p in exported_parameters:
        visible_when = p.get("visibleWhen")
        if not visible_when:
            continue
        refs = collect_visible_when_param_refs(visible_when)
        for ref in refs:
            if ref == p["id"]:
                raise ValueError(
                    f'{label}: parameter "{p["id"]}" visibleWhen cannot reference itself'
                )
            if ref not in ids:
                raise ValueError(
                    f'{label}: parameter "{p["id"]}" visibleWhen references unknown '
                    f'parameter "{ref}"'
                )
