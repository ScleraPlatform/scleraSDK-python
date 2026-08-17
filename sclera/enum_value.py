def is_enum_primitive(value):
    if isinstance(value, bool) or isinstance(value, str):
        return True
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return True
    return False


class EnumValue:
    """A single enum choice: a primitive, or a { key, value } pair.

    `value` is sent to action exec; `key` is the dropdown label.
    """

    def __init__(self, arg):
        if is_enum_primitive(arg):
            self._value = arg
            self._key = str(arg)
            self._primitive = True
            return

        if not isinstance(arg, dict):
            raise ValueError("EnumValue must be a string, number, boolean, or { key, value }")

        key = arg.get("key")
        value = arg.get("value")
        if not isinstance(key, str) or len(key) == 0:
            raise ValueError("EnumValue key must be a non-empty string")
        if not is_enum_primitive(value):
            raise ValueError("EnumValue value must be a string, number, or boolean")

        self._key = key
        self._value = value
        self._primitive = False

    @property
    def key(self):
        return self._key

    @property
    def value(self):
        return self._value

    @staticmethod
    def from_item(item):
        if isinstance(item, EnumValue):
            return item
        return EnumValue(item)

    def export(self):
        if self._primitive:
            return self._value
        return {"key": self._key, "value": self._value}
