"""Shared helpers for the multi-language ("i18n") catalog annex used by
Action, Event and Subdevice. See docs-drafts/i18n-catalogs.md (server repo)
for the wire format this mirrors.
"""

import json
import re

MAX_I18N_LOCALES = 20
MAX_I18N_BYTES = 16 * 1024

LOCALE_TAG_RE = re.compile(r"^[a-zA-Z]{2,3}(-[A-Za-z0-9]{2,8})*$")


def is_valid_locale_tag(tag):
    return isinstance(tag, str) and bool(LOCALE_TAG_RE.match(tag))


def assert_valid_locale_tag(tag, label):
    if not is_valid_locale_tag(tag):
        raise ValueError(f'{label}: "{tag}" is not a valid locale tag (e.g. "en", "es", "pt-BR")')


def assert_valid_default_locale(locale, label):
    if locale is None:
        return
    assert_valid_locale_tag(locale, f"{label} defaultLocale")


def assert_valid_translation(locale, translation, *, allowed_groups, label,
                              parameter_ids=None, output_ids=None,
                              payload_ids=None, enum_parameter_ids=None):
    """Validates one locale's translation dict against the ids that actually
    exist on the resource, then returns it unchanged (for chaining)."""
    assert_valid_locale_tag(locale, f"{label} i18n locale")

    if not isinstance(translation, dict):
        raise ValueError(f"{label} i18n.{locale} must be a dict")

    for key in translation.keys():
        if key not in allowed_groups:
            raise ValueError(
                f'{label} i18n.{locale} has an unsupported field "{key}" '
                f'(allowed: {", ".join(allowed_groups)})'
            )

    if "name" in translation and translation["name"] is not None and not isinstance(translation["name"], str):
        raise ValueError(f"{label} i18n.{locale}.name must be a string")
    if "description" in translation and translation["description"] is not None and not isinstance(translation["description"], str):
        raise ValueError(f"{label} i18n.{locale}.description must be a string")

    for group, allowed_ids in (
        ("parameters", parameter_ids),
        ("outputs", output_ids),
        ("payload", payload_ids),
    ):
        if group not in translation:
            continue
        group_value = translation[group]
        if not isinstance(group_value, dict):
            raise ValueError(f"{label} i18n.{locale}.{group} must be a dict")
        for item_id, value in group_value.items():
            if allowed_ids is not None and item_id not in allowed_ids:
                raise ValueError(f'{label} i18n.{locale}.{group} references unknown id "{item_id}"')
            if not isinstance(value, dict):
                raise ValueError(f"{label} i18n.{locale}.{group}.{item_id} must be a dict")
            for k in value.keys():
                if k not in ("name", "description"):
                    raise ValueError(f'{label} i18n.{locale}.{group}.{item_id} has an unsupported field "{k}"')

    if "enumValues" in translation:
        enum_values = translation["enumValues"]
        if not isinstance(enum_values, dict):
            raise ValueError(f"{label} i18n.{locale}.enumValues must be a dict")
        for param_id, labels in enum_values.items():
            if enum_parameter_ids is not None and param_id not in enum_parameter_ids:
                raise ValueError(f'{label} i18n.{locale}.enumValues references unknown id "{param_id}"')
            if not isinstance(labels, dict):
                raise ValueError(f"{label} i18n.{locale}.enumValues.{param_id} must be a dict")

    return translation


def assert_within_limits(i18n, label):
    if len(i18n) > MAX_I18N_LOCALES:
        raise ValueError(f"{label} i18n declares {len(i18n)} locales (max {MAX_I18N_LOCALES})")
    size = len(json.dumps(i18n).encode("utf-8"))
    if size > MAX_I18N_BYTES:
        raise ValueError(f"{label} i18n is {size} bytes (max {MAX_I18N_BYTES})")
