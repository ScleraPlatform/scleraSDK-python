VALID_TYPES = ("string", "number", "boolean", "object", "array")


class ActionParameter:
    def __init__(self):
        self._id = None
        self._name = None
        self._description = None
        self._type = "string"
        self._required = False
        self._defaultValue = None
        self._has_default = False

    def setId(self, id: str):
        if not isinstance(id, str) or len(id) == 0:
            raise ValueError("ActionParameter id must be a non-empty string")
        self._id = id
        return self

    def setName(self, name: str):
        if not isinstance(name, str) or len(name) == 0:
            raise ValueError("ActionParameter name must be a non-empty string")
        self._name = name
        return self

    def setDescription(self, description: str):
        if not isinstance(description, str):
            raise ValueError("ActionParameter description must be a string")
        self._description = description
        return self

    def setType(self, type: str):
        if type not in VALID_TYPES:
            raise ValueError(f"ActionParameter type must be one of: {', '.join(VALID_TYPES)}")
        self._type = type
        return self

    def setRequired(self, required: bool):
        if not isinstance(required, bool):
            raise ValueError("ActionParameter required must be a boolean")
        self._required = required
        return self

    def setDefaultValue(self, defaultValue):
        self._defaultValue = defaultValue
        self._has_default = True
        return self

    def export(self) -> dict:
        if not self._id:
            raise ValueError("ActionParameter requires an id")
        if not self._name:
            raise ValueError("ActionParameter requires a name")

        obj = {"id": self._id, "name": self._name, "type": self._type}

        if self._description is not None:
            obj["description"] = self._description
        if self._required:
            obj["required"] = True
        if self._has_default:
            obj["defaultValue"] = self._defaultValue

        return obj
