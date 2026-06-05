from .mutable_resource import MutableResource
from .resource_id import parse_resource_ctor_arg, require_resource_id

VALID_TYPES = ("string", "number", "boolean", "object", "array")


class ActionParameter(MutableResource):
    def __init__(self, arg=None):
        super().__init__()
        opts = parse_resource_ctor_arg(arg)
        self._id = require_resource_id(opts.get("id"), "ActionParameter")
        self._name = None
        self._description = None
        self._type = "string"
        self._required = False
        self._defaultValue = None
        self._has_default = False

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

    @property
    def id(self):
        return self._id

    def setName(self, name, opts=None):
        if not isinstance(name, str) or len(name) == 0:
            raise ValueError("ActionParameter name must be a non-empty string")
        self._name = name
        self._notify_change(opts)
        return self

    def setDescription(self, description, opts=None):
        if not isinstance(description, str):
            raise ValueError("ActionParameter description must be a string")
        self._description = description
        self._notify_change(opts)
        return self

    def setType(self, type, opts=None):
        if type not in VALID_TYPES:
            raise ValueError(f"ActionParameter type must be one of: {', '.join(VALID_TYPES)}")
        self._type = type
        self._notify_change(opts)
        return self

    def setRequired(self, required, opts=None):
        if not isinstance(required, bool):
            raise ValueError("ActionParameter required must be a boolean")
        self._required = required
        self._notify_change(opts)
        return self

    def setDefaultValue(self, defaultValue, opts=None):
        self._defaultValue = defaultValue
        self._has_default = True
        self._notify_change(opts)
        return self

    def export(self) -> dict:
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
