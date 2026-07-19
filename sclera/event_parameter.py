from .mutable_resource import MutableResource
from .resource_id import parse_resource_ctor_arg, require_resource_id

VALID_TYPES = ("string", "number", "boolean", "enum", "array")


class EventParameter(MutableResource):
    def __init__(self, arg=None):
        super().__init__()
        opts = parse_resource_ctor_arg(arg)
        self._id = require_resource_id(opts.get("id"), "EventParameter")
        self._name = None
        self._description = None
        self._type = "string"
        self._required = False
        self._defaultValue = None
        self._has_default = False
        self._enumValues = None

        if opts.get("name"):
            self.setName(opts["name"], {"sync": False})
        if opts.get("description") is not None:
            self.setDescription(opts["description"], {"sync": False})
        if opts.get("type"):
            self.setType(opts["type"], {"sync": False})
        if opts.get("required") is not None:
            self.setRequired(opts["required"], {"sync": False})
        if opts.get("defaultValue") is not None:
            self.setDefaultValue(opts["defaultValue"], {"sync": False})
        if opts.get("enumValues") is not None:
            self.setEnumValues(opts["enumValues"], {"sync": False})

    @property
    def id(self):
        return self._id

    @property
    def type(self):
        return self._type

    def setName(self, name, opts=None):
        if not isinstance(name, str) or len(name) == 0:
            raise ValueError("EventParameter name must be a non-empty string")
        self._name = name
        self._notify_change(opts)
        return self

    def setDescription(self, description, opts=None):
        if not isinstance(description, str):
            raise ValueError("EventParameter description must be a string")
        self._description = description
        self._notify_change(opts)
        return self

    def setType(self, type, opts=None):
        if type not in VALID_TYPES:
            raise ValueError(f"EventParameter type must be one of: {', '.join(VALID_TYPES)}")
        self._type = type
        self._notify_change(opts)
        return self

    def setRequired(self, required, opts=None):
        if not isinstance(required, bool):
            raise ValueError("EventParameter required must be a boolean")
        self._required = required
        self._notify_change(opts)
        return self

    def setDefaultValue(self, defaultValue, opts=None):
        self._defaultValue = defaultValue
        self._has_default = True
        self._notify_change(opts)
        return self

    def setEnumValues(self, enumValues, opts=None):
        if not isinstance(enumValues, list):
            raise ValueError("EventParameter enumValues must be a list")
        self._enumValues = enumValues
        self._notify_change(opts)
        return self

    def export(self) -> dict:
        if not self._name:
            raise ValueError("EventParameter requires a name")
        if self._type == "enum" and (not self._enumValues or len(self._enumValues) == 0):
            raise ValueError(f'EventParameter "{self._id}" of type enum requires enumValues')

        obj = {"name": self._name, "type": self._type}

        if self._description is not None:
            obj["description"] = self._description
        if self._required:
            obj["required"] = True
        if self._has_default:
            obj["default"] = self._defaultValue
        if self._enumValues is not None:
            obj["enumValues"] = self._enumValues

        return obj
