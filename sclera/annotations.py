"""Action annotations: the same concept as `readOnlyHint` / `destructiveHint` /
`idempotentHint` on MCP tools. Optional, per-key -- a missing key does not
get filled in on export ("se exportan tal cual"); consumers (editor, broker,
MCP bridge) apply ``ANNOTATION_DEFAULTS`` themselves when a key is absent.
Defaults are intentionally the conservative/dangerous case: a plugin that
says nothing must never be assumed safe.

See docs/PLAN_MIGRACION_PLUGINS_V2.md §1.6.
"""

ANNOTATION_DEFAULTS = {
    "readOnly": False,
    "destructive": True,
    "idempotent": False,
}

ANNOTATION_KEYS = tuple(ANNOTATION_DEFAULTS.keys())


def assert_valid_annotations(annotations, label):
    """Validates a raw annotations dict and returns a normalized copy
    containing only the keys that were actually provided (no
    default-filling)."""
    if annotations is None:
        return None
    if not isinstance(annotations, dict):
        raise ValueError(f"{label}: annotations must be a dict")

    out = {}
    for key, value in annotations.items():
        if key not in ANNOTATION_KEYS:
            raise ValueError(
                f'{label}: unknown annotation "{key}" '
                f'(expected one of {", ".join(ANNOTATION_KEYS)})'
            )
        if not isinstance(value, bool):
            raise ValueError(f"{label}: annotations.{key} must be a bool")
        out[key] = value
    return out


def resolve_annotations(annotations):
    """Merges a (possibly partial or absent) annotations dict with the
    conservative defaults, for consumers that need a fully-resolved view."""
    resolved = dict(ANNOTATION_DEFAULTS)
    resolved.update(annotations or {})
    return resolved
