from jsonschema import Draft7Validator
from jsonschema.exceptions import ValidationError


def _check_declared_type(value, type_name):
    if type_name == "string":
        return isinstance(value, str)
    if type_name == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if type_name == "boolean":
        return isinstance(value, bool)
    if type_name == "object":
        return isinstance(value, dict)
    if type_name == "array":
        return isinstance(value, list)
    return True


def validate_field_value(value, field_def, *, field_id="value"):
    if not field_def:
        return

    output_schema = field_def.get("outputSchema")
    if output_schema is not None:
        try:
            Draft7Validator(output_schema).validate(value)
        except ValidationError as err:
            path = ".".join(str(p) for p in err.absolute_path) or "/"
            raise ValueError(
                f'Field "{field_id}" failed outputSchema validation: {path} {err.message}'
            ) from err
        return

    declared = field_def.get("type")
    if declared and not _check_declared_type(value, declared):
        got = "array" if isinstance(value, list) else type(value).__name__
        raise ValueError(f'Field "{field_id}" expected type {declared}, got {got}')


def validate_event_payload(payload, payload_schema):
    if not payload_schema or not payload_schema.get("properties"):
        return
    if not isinstance(payload, dict):
        raise ValueError("Event payload must be a plain object")

    for key, field_def in payload_schema["properties"].items():
        if key not in payload:
            continue
        validate_field_value(payload[key], field_def, field_id=key)


def validate_action_result(result, outputs):
    if not outputs:
        return
    if result is None:
        return
    if not isinstance(result, dict):
        raise ValueError("Action result must be a dict keyed by output id")

    for output in outputs:
        output_id = output.get("id") if isinstance(output, dict) else output.id
        exported = output if isinstance(output, dict) else output.export()
        if output_id not in result:
            continue
        validate_field_value(result[output_id], exported, field_id=output_id)
