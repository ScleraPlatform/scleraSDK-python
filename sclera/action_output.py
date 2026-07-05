from .mutable_resource import MutableResource
from .resource_id import parse_resource_ctor_arg, require_resource_id

VALID_TYPES = ("string", "number", "boolean", "object", "array")


class ActionOutput(MutableResource):
    def __init__(self, arg=None):
        super().__init__()
        opts = parse_resource_ctor_arg(arg)
        self._id = require_resource_id(opts.get("id"), "ActionOutput")
        self._name = None
        self._description = None
        self._type = "string"
        self._schema = None
        self._items = None

        if opts.get("name"):
            self.setName(opts["name"], {"sync": False})
        if opts.get("description") is not None:
            self.setDescription(opts["description"], {"sync": False})
        if opts.get("type"):
            self.setType(opts["type"], {"sync": False})
        if opts.get("schema") is not None:
            self.setSchema(opts["schema"], {"sync": False})
        if opts.get("items") is not None:
            self.setItems(opts["items"], {"sync": False})

    @property
    def id(self):
        return self._id

    def setName(self, name, opts=None):
        if not isinstance(name, str) or len(name) == 0:
            raise ValueError("ActionOutput name must be a non-empty string")
        self._name = name
        self._notify_change(opts)
        return self

    def setDescription(self, description, opts=None):
        if not isinstance(description, str):
            raise ValueError("ActionOutput description must be a string")
        self._description = description
        self._notify_change(opts)
        return self

    def setType(self, type, opts=None):
        if type not in VALID_TYPES:
            raise ValueError(f"ActionOutput type must be one of: {', '.join(VALID_TYPES)}")
        self._type = type
        self._notify_change(opts)
        return self

    def setSchema(self, schema, opts=None):
        if not isinstance(schema, dict):
            raise ValueError("ActionOutput schema must be a dict")
        self._schema = dict(schema)
        self._notify_change(opts)
        return self

    def setItems(self, items, opts=None):
        if not isinstance(items, dict):
            raise ValueError("ActionOutput items must be a dict")
        self._items = dict(items)
        self._notify_change(opts)
        return self

    def export(self) -> dict:
        if not self._name:
            raise ValueError("ActionOutput requires a name")

        obj = {"id": self._id, "name": self._name, "type": self._type}

        if self._description is not None:
            obj["description"] = self._description
        if self._schema is not None:
            obj["schema"] = self._schema
        if self._items is not None:
            obj["items"] = self._items

        return obj
