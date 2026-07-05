import re

HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


def assert_hex_color(color):
    if not isinstance(color, str) or not HEX_COLOR_RE.match(color.strip()):
        raise ValueError("color must be #RRGGBB hex")
    return color.strip().upper()


def normalize_optional_color(color):
    if color is None:
        return None
    return assert_hex_color(color)
