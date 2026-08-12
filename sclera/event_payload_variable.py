from .mutable_resource import MutableResource
from .resource_id import parse_resource_ctor_arg, require_resource_id

VALID_TYPES = ("string", "number", "boolean", "object", "array")


class EventPayloadVariable(MutableResource):
    def __init__(self, arg=None):
        super().__init__()
        opts = parse_resource_ctor_arg(arg)
        self._id = require_resource_id(opts.get("id"), "EventPayloadVariable")
        self._name = None
        self._description = None
        self._type = "string"
        self._default_value = None
        self._has_default = False
        self._output_schema = None

        if opts.get("name"):
            self.setName(opts["name"], {"sync": False})
        if opts.get("description") is not None:
            self.setDescription(opts["description"], {"sync": False})
        if opts.get("type"):
            self.setType(opts["type"], {"sync": False})
        if opts.get("defaultValue") is not None:
            self.setDefaultValue(opts["defaultValue"], {"sync": False})
        if opts.get("outputSchema") is not None:
            self.setOutputSchema(opts["outputSchema"], {"sync": False})

    @property
    def id(self):
        return self._id

    @property
    def outputSchema(self):
        return dict(self._output_schema) if self._output_schema is not None else None

    def setName(self, name, opts=None):
        self._name = name
        self._notify_change(opts)
        return self

    def setDescription(self, description, opts=None):
        self._description = description
        self._notify_change(opts)
        return self

    def setType(self, type, opts=None):
        if type not in VALID_TYPES:
            raise ValueError(f"EventPayloadVariable type must be one of: {', '.join(VALID_TYPES)}")
        self._type = type
        self._notify_change(opts)
        return self

    def setDefaultValue(self, value, opts=None):
        self._default_value = value
        self._has_default = True
        self._notify_change(opts)
        return self

    def setOutputSchema(self, schema, opts=None):
        if not isinstance(schema, dict):
            raise ValueError("EventPayloadVariable outputSchema must be a dict")
        self._output_schema = dict(schema)
        self._notify_change(opts)
        return self

    def export(self) -> dict:
        obj = {"name": self._name, "type": self._type}

        if self._description:
            obj["description"] = self._description
        if self._has_default:
            obj["default"] = self._default_value
        if self._output_schema is not None:
            obj["outputSchema"] = self._output_schema

        return obj
