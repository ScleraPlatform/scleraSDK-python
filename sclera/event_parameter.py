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
        self._optionsFrom = None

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
        if opts.get("optionsFrom") is not None:
            self.setOptionsFrom(opts["optionsFrom"], {"sync": False})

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

    def setOptionsFrom(self, optionsFrom, opts=None):
        """Populate this (enum) parameter's dropdown from a catalog
        Collection instead of (or in addition to) a fixed enumValues list
        (plan v2.3 §1.3)."""
        if not isinstance(optionsFrom, dict):
            raise ValueError("EventParameter optionsFrom must be a dict")
        collection = optionsFrom.get("collection")
        value = optionsFrom.get("value")
        label = optionsFrom.get("label")
        filter_ = optionsFrom.get("filter")
        strict = optionsFrom.get("strict")
        if not isinstance(collection, str) or len(collection) == 0:
            raise ValueError(f'EventParameter "{self._id}": optionsFrom.collection must be a non-empty string')
        if not isinstance(value, str) or len(value) == 0:
            raise ValueError(f'EventParameter "{self._id}": optionsFrom.value must be a non-empty string')
        if not isinstance(label, str) or len(label) == 0:
            raise ValueError(f'EventParameter "{self._id}": optionsFrom.label must be a non-empty string')
        if filter_ is not None and not isinstance(filter_, list):
            raise ValueError(f'EventParameter "{self._id}": optionsFrom.filter must be a list')
        resolved = {"collection": collection, "value": value, "label": label}
        if filter_ is not None:
            resolved["filter"] = filter_
        if strict is not None:
            resolved["strict"] = bool(strict)
        self._optionsFrom = resolved
        self._notify_change(opts)
        return self

    def export(self) -> dict:
        if not self._name:
            raise ValueError("EventParameter requires a name")
        has_enum_values = bool(self._enumValues)
        if self._type == "enum" and not has_enum_values and not self._optionsFrom:
            raise ValueError(f'EventParameter "{self._id}" of type enum requires enumValues or optionsFrom')
        if self._optionsFrom and self._type != "enum":
            raise ValueError(f'EventParameter "{self._id}" has optionsFrom but is not of type enum')

        obj = {"name": self._name, "type": self._type}

        if self._description is not None:
            obj["description"] = self._description
        if self._required:
            obj["required"] = True
        if self._has_default:
            obj["default"] = self._defaultValue
        if self._enumValues is not None:
            obj["enumValues"] = self._enumValues
        if self._optionsFrom is not None:
            obj["optionsFrom"] = self._optionsFrom

        return obj
