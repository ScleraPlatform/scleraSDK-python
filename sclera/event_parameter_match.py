"""Match listener/flow subscription parameters against emit match values."""

import json


def match_event_parameters(sub_params, match_values):
    if sub_params is None or not isinstance(sub_params, dict):
        return True
    if len(sub_params) == 0:
        return True

    match = match_values if isinstance(match_values, dict) else {}

    for key, expected in sub_params.items():
        if expected is None:
            continue
        actual = match.get(key)
        if isinstance(expected, list):
            if not any(_json_equal(item, actual) for item in expected):
                return False
            continue
        if not _json_equal(expected, actual):
            return False
    return True


def _json_equal(a, b):
    if a is b:
        return True
    if type(a) is not type(b):
        # Allow int/float numeric equality
        if isinstance(a, (int, float)) and isinstance(b, (int, float)):
            return a == b
        return False
    if isinstance(a, (dict, list)):
        try:
            return json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)
        except (TypeError, ValueError):
            return False
    return a == b


def match_values_from_payload(payload, parameter_schema):
    props = (parameter_schema or {}).get("properties")
    if not props or not isinstance(payload, dict):
        return {}
    return {key: payload[key] for key in props if key in payload}
