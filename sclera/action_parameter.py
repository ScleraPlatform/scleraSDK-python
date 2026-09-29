from .enum_value import EnumValue, is_enum_primitive
from .mutable_resource import MutableResource
from .resource_id import parse_resource_ctor_arg, require_resource_id
from .visible_when import assert_valid_visible_when_condition

VALID_TYPES = ("string", "number", "boolean", "object", "array", "enum")
OPTION_TYPES = frozenset(("string", "number", "boolean", "enum"))


def resolve_action_parameter_display(param):
    type_ = (param or {}).get("type") or "string"
    show_as_option = param.get("showAsOption") if param else None
    show_as_socket = param.get("showAsSocket") if param else None
    return {
        "showAsOption": show_as_option if show_as_option is not None else (type_ == "enum"),
        "showAsSocket": show_as_socket if show_as_socket is not None else (type_ != "enum"),
    }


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
        self._enumValues = None
        self._showAsOption = None
        self._showAsSocket = None
        self._optionsFrom = None
        self._visibleWhen = None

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
        if "showAsOption" in opts:
            self.setShowAsOption(opts["showAsOption"], {"sync": False})
        if "showAsSocket" in opts:
            self.setShowAsSocket(opts["showAsSocket"], {"sync": False})
        if opts.get("optionsFrom") is not None:
            self.setOptionsFrom(opts["optionsFrom"], {"sync": False})
        if opts.get("visibleWhen") is not None:
            self.setVisibleWhen(opts["visibleWhen"], {"sync": False})

    @property
    def id(self):
        return self._id

    @property
    def type(self):
        return self._type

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

    def setEnumValues(self, enumValues, opts=None):
        if not isinstance(enumValues, list) or len(enumValues) == 0:
            raise ValueError("ActionParameter enumValues must be a non-empty list")
        self._enumValues = [EnumValue.from_item(item) for item in enumValues]
        self._assert_unique_enum_values()
        self._notify_change(opts)
        return self

    def setShowAsOption(self, showAsOption, opts=None):
        if not isinstance(showAsOption, bool):
            raise ValueError("ActionParameter showAsOption must be a boolean")
        self._showAsOption = showAsOption
        self._notify_change(opts)
        return self

    def setShowAsSocket(self, showAsSocket, opts=None):
        if not isinstance(showAsSocket, bool):
            raise ValueError("ActionParameter showAsSocket must be a boolean")
        self._showAsSocket = showAsSocket
        self._notify_change(opts)
        return self

    def setOptionsFrom(self, optionsFrom, opts=None):
        """Populate this (enum) parameter's dropdown from a catalog
        Collection instead of (or in addition to) a fixed enumValues list
        (plan v2.3 §1.3). Only valid when type is "enum".
        `optionsFrom`: {"collection": str, "value": str, "label": str, "filter"?: list, "strict"?: bool}."""
        if not isinstance(optionsFrom, dict):
            raise ValueError("ActionParameter optionsFrom must be a dict")
        collection = optionsFrom.get("collection")
        value = optionsFrom.get("value")
        label = optionsFrom.get("label")
        filter_ = optionsFrom.get("filter")
        strict = optionsFrom.get("strict")
        if not isinstance(collection, str) or len(collection) == 0:
            raise ValueError(f'ActionParameter "{self._id}": optionsFrom.collection must be a non-empty string')
        if not isinstance(value, str) or len(value) == 0:
            raise ValueError(f'ActionParameter "{self._id}": optionsFrom.value must be a non-empty string')
        if not isinstance(label, str) or len(label) == 0:
            raise ValueError(f'ActionParameter "{self._id}": optionsFrom.label must be a non-empty string')
        if filter_ is not None and not isinstance(filter_, list):
            raise ValueError(f'ActionParameter "{self._id}": optionsFrom.filter must be a list')
        resolved = {"collection": collection, "value": value, "label": label}
        if filter_ is not None:
            resolved["filter"] = filter_
        if strict is not None:
            resolved["strict"] = bool(strict)
        self._optionsFrom = resolved
        self._notify_change(opts)
        return self

    def setVisibleWhen(self, visibleWhen, opts=None):
        """Declarative visibility condition, evaluated by the flow editor
        against the current values of the *other* parameters of the same
        action. Replaces the old "one action, several behaviors" mutation
        pattern; see docs/PLAN_MIGRACION_PLUGINS_V2.md #1.2."""
        assert_valid_visible_when_condition(visibleWhen, f'ActionParameter "{self._id}"')
        self._visibleWhen = visibleWhen
        self._notify_change(opts)
        return self

    @property
    def visibleWhen(self):
        return self._visibleWhen

    def _assert_unique_enum_values(self):
        seen_values = set()
        for item in self._enumValues:
            token = f"{type(item.value).__name__}:{item.value}"
            if token in seen_values:
                raise ValueError(
                    f'ActionParameter "{self._id}" has duplicate enum value {item.value!r}'
                )
            seen_values.add(token)

        seen_keys = set()
        for item in self._enumValues:
            exported = item.export()
            if is_enum_primitive(exported):
                continue
            if item.key in seen_keys:
                raise ValueError(
                    f'ActionParameter "{self._id}" has duplicate enum key "{item.key}"'
                )
            seen_keys.add(item.key)

    def _resolved_display(self):
        return resolve_action_parameter_display({
            "type": self._type,
            "showAsOption": self._showAsOption,
            "showAsSocket": self._showAsSocket,
        })

    def export(self) -> dict:
        if not self._name:
            raise ValueError("ActionParameter requires a name")
        has_enum_values = bool(self._enumValues)
        if self._type == "enum" and not has_enum_values and not self._optionsFrom:
            raise ValueError(f'ActionParameter "{self._id}" of type enum requires enumValues or optionsFrom')
        if self._optionsFrom and self._type != "enum":
            raise ValueError(f'ActionParameter "{self._id}" has optionsFrom but is not of type enum')

        flags = self._resolved_display()
        show_as_option = flags["showAsOption"]
        show_as_socket = flags["showAsSocket"]
        if not show_as_option and not show_as_socket:
            raise ValueError(
                f'ActionParameter "{self._id}" must have showAsOption or showAsSocket set to true'
            )
        if show_as_option and self._type not in OPTION_TYPES:
            raise ValueError(
                f'ActionParameter "{self._id}" of type {self._type} cannot use showAsOption'
            )

        obj = {
            "id": self._id,
            "name": self._name,
            "type": self._type,
            "showAsOption": show_as_option,
            "showAsSocket": show_as_socket,
        }

        if self._description is not None:
            obj["description"] = self._description
        if self._required:
            obj["required"] = True
        if self._has_default:
            obj["defaultValue"] = self._defaultValue
        if self._enumValues is not None:
            obj["enumValues"] = [item.export() for item in self._enumValues]
        if self._optionsFrom is not None:
            obj["optionsFrom"] = self._optionsFrom
        if self._visibleWhen is not None:
            obj["visibleWhen"] = self._visibleWhen

        return obj
