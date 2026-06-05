def require_resource_id(id, label="Resource"):
    if not isinstance(id, str) or len(id) == 0:
        raise ValueError(f"{label} id must be a non-empty string")
    return id


def parse_resource_ctor_arg(arg=None):
    if isinstance(arg, str):
        return {"id": arg}
    if isinstance(arg, dict):
        return arg
    return {}
