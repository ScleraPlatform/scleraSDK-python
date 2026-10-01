import asyncio
import inspect

from .action_parameter import ActionParameter
from .action_output import ActionOutput
from .mutable_resource import MutableResource
from .resource_id import parse_resource_ctor_arg, require_resource_id
from .color import normalize_optional_color
from .output_schema_validate import validate_action_result
from .i18n import assert_valid_default_locale, assert_valid_translation, assert_within_limits
from .visible_when import assert_valid_visible_when_references
from .annotations import assert_valid_annotations, resolve_annotations
from .visible_when import assert_valid_visible_when_references


def normalize_exec_result(raw, outputs, action_id):
    if not outputs:
        return raw

    if len(outputs) == 1:
        output_id = outputs[0].id
        if isinstance(raw, dict) and output_id in raw:
            return raw
        return {output_id: raw}

    if not isinstance(raw, dict):
        raise ValueError(
            f'Action "{action_id}" with multiple outputs must return a dict keyed by output id'
        )
    return raw


class Action(MutableResource):
    def __init__(self, arg=None):
        super().__init__()
        opts = parse_resource_ctor_arg(arg)
        self._id = require_resource_id(opts.get("id"), "Action")
        self._name = None
        self._description = None
        self._color = None
        self._hidden = None
        self._annotations = None
        self._parameters = []
        self._outputs = []
        self._exec = None
        self._parameter_unsubs = {}
        self._output_unsubs = {}
        self._default_locale = None
        self._i18n = {}

        if opts.get("name"):
            self.setName(opts["name"], {"sync": False})
        if opts.get("description") is not None:
            self.setDescription(opts["description"], {"sync": False})
        if opts.get("color") is not None:
            self.setColor(opts["color"], {"sync": False})
        if "hidden" in opts and opts["hidden"] is not None:
            self.setHidden(opts["hidden"], {"sync": False})
        if opts.get("annotations") is not None:
            self.setAnnotations(opts["annotations"], {"sync": False})
        if opts.get("exec"):
            self.setExec(opts["exec"])
        for parameter in opts.get("parameters") or []:
            self.addParameter(parameter, {"sync": False})
        for output in opts.get("outputs") or []:
            self.addOutput(output, {"sync": False})

    @property
    def id(self):
        return self._id

    def _bind_parameter(self, parameter, opts):
        if parameter in self._parameter_unsubs:
            return
        self._parameter_unsubs[parameter] = parameter.onChange(
            lambda p_opts: self._notify_change(p_opts or opts)
        )

    def _unbind_parameter(self, parameter):
        unsub = self._parameter_unsubs.pop(parameter, None)
        if unsub:
            unsub()

    def _bind_output(self, output, opts):
        if output in self._output_unsubs:
            return
        self._output_unsubs[output] = output.onChange(
            lambda p_opts: self._notify_change(p_opts or opts)
        )

    def _unbind_output(self, output):
        unsub = self._output_unsubs.pop(output, None)
        if unsub:
            unsub()

    def setName(self, name, opts=None):
        if not isinstance(name, str) or len(name) == 0:
            raise ValueError("Action name must be a non-empty string")
        self._name = name
        self._notify_change(opts)
        return self

    def setDescription(self, description, opts=None):
        if not isinstance(description, str):
            raise ValueError("Action description must be a string")
        self._description = description
        self._notify_change(opts)
        return self

    def setColor(self, color, opts=None):
        self._color = normalize_optional_color(color)
        self._notify_change(opts)
        return self

    def setHidden(self, hidden, opts=None):
        """When True, the flow editor omits this action from the palette.
        Existing nodes and exec still work."""
        if not isinstance(hidden, bool):
            raise ValueError("Action hidden must be a bool")
        self._hidden = hidden
        self._notify_change(opts)
        return self

    @property
    def hidden(self):
        return self._hidden

    def setAnnotations(self, annotations, opts=None):
        """MCP-style hints (`readOnly` / `destructive` / `idempotent`), all
        optional. Missing keys are exported as-is (not filled in) --
        consumers apply `resolve_annotations`'s conservative defaults
        themselves. See docs/PLAN_MIGRACION_PLUGINS_V2.md §1.6."""
        self._annotations = assert_valid_annotations(annotations, f'Action "{self._id}"')
        self._notify_change(opts)
        return self

    @property
    def annotations(self):
        """Raw annotations as declared (only the keys that were set), or None."""
        return dict(self._annotations) if self._annotations is not None else None

    @property
    def effectiveAnnotations(self):
        """Annotations merged with the conservative defaults."""
        return resolve_annotations(self._annotations)

    def setDefaultLocale(self, locale, opts=None):
        """Locale that name/description/parameter/output/enum base text is
        written in. Purely documentary; defaults to "en" server-side when
        omitted."""
        assert_valid_default_locale(locale, f'Action "{self._id}"')
        self._default_locale = locale
        self._notify_change(opts)
        return self

    def _allowed_ids(self):
        return {
            "parameter_ids": {p.id for p in self._parameters},
            "output_ids": {o.id for o in self._outputs},
            "enum_parameter_ids": {p.id for p in self._parameters if p.type == "enum"},
        }

    def setTranslations(self, translations, opts=None):
        """Replace the whole i18n annex with `translations` (keyed by
        locale). Validates that every referenced parameter/output/enum id
        actually exists on this action."""
        if not isinstance(translations, dict):
            raise ValueError(f'Action "{self._id}": translations must be a dict keyed by locale')
        ids = self._allowed_ids()
        next_i18n = {}
        for locale, translation in translations.items():
            next_i18n[locale] = assert_valid_translation(
                locale,
                translation,
                allowed_groups=["name", "description", "parameters", "outputs", "enumValues"],
                label=f'Action "{self._id}"',
                **ids,
            )
        assert_within_limits(next_i18n, f'Action "{self._id}"')
        self._i18n = next_i18n
        self._notify_change(opts)
        return self

    def addTranslation(self, locale, translation, opts=None):
        """Add/replace a single locale's translation without touching the others."""
        merged = dict(self._i18n)
        merged[locale] = translation
        return self.setTranslations(merged, opts)

    @property
    def defaultLocale(self):
        return self._default_locale

    @property
    def i18n(self):
        return self._i18n

    def addParameter(self, parameter, opts=None):
        if not isinstance(parameter, ActionParameter):
            raise TypeError("parameter must be an ActionParameter instance")
        self._bind_parameter(parameter, opts)
        self._parameters.append(parameter)
        self._notify_change(opts)
        return self

    def setParameters(self, parameters, opts=None):
        if not isinstance(parameters, list) or not all(
            isinstance(p, ActionParameter) for p in parameters
        ):
            raise TypeError("parameters must be a list of ActionParameter instances")
        for unsub in self._parameter_unsubs.values():
            unsub()
        self._parameter_unsubs.clear()
        for parameter in parameters:
            self._bind_parameter(parameter, opts)
        self._parameters = parameters
        self._notify_change(opts)
        return self

    def addOutput(self, output, opts=None):
        if not isinstance(output, ActionOutput):
            raise TypeError("output must be an ActionOutput instance")
        self._bind_output(output, opts)
        self._outputs.append(output)
        self._notify_change(opts)
        return self

    def setOutputs(self, outputs, opts=None):
        if not isinstance(outputs, list) or not all(
            isinstance(o, ActionOutput) for o in outputs
        ):
            raise TypeError("outputs must be a list of ActionOutput instances")
        for unsub in self._output_unsubs.values():
            unsub()
        self._output_unsubs.clear()
        for output in outputs:
            self._bind_output(output, opts)
        self._outputs = outputs
        self._notify_change(opts)
        return self

    def setExec(self, fn):
        if not callable(fn):
            raise TypeError("exec must be callable")
        self._exec = fn
        return self

    @staticmethod
    def _is_subdevice_like(value):
        return (
            value is not None
            and hasattr(value, "externalId")
            and isinstance(getattr(value, "externalId", None), str)
            and callable(getattr(value, "export", None))
            and callable(getattr(value, "getActionsArray", None))
        )

    @staticmethod
    def _is_inbound_exec_context(value):
        return (
            isinstance(value, dict)
            and ("subdeviceId" in value or "targetId" in value)
        )

    def _context_from_target_spec(self, target_spec):
        if target_spec is None:
            return {
                "externalId": None,
                "targetId": None,
                "subdeviceId": None,
                "subdevice": None,
            }
        if isinstance(target_spec, str):
            return {
                "externalId": target_spec,
                "targetId": None,
                "subdeviceId": None,
                "subdevice": None,
            }
        if self._is_subdevice_like(target_spec):
            target_id = None
            try:
                target_id = target_spec.emitterId
            except Exception:
                pass
            return {
                "externalId": target_spec.externalId,
                "targetId": target_id,
                "subdeviceId": target_id,
                "subdevice": target_spec,
            }
        raise ValueError(
            f'Action "{self._id}": target must be an externalId string or a Subdevice instance'
        )

    def _finalize_exec_result(self, raw):
        normalized = normalize_exec_result(raw, self._outputs, self._id)
        if self._outputs:
            validate_action_result(
                normalized,
                [o.export() for o in self._outputs],
            )
        return normalized

    async def exec(self, params=None, caller=None, target_spec=None):
        if not self._exec:
            raise RuntimeError(f'Action "{self._id}" has no exec function')

        context = (
            target_spec
            if self._is_inbound_exec_context(target_spec)
            else self._context_from_target_spec(target_spec)
        )

        call_args = [params or {}]
        sig = inspect.signature(self._exec)
        params_list = list(sig.parameters.values())
        if len(params_list) >= 2:
            call_args.append(caller)
        if len(params_list) >= 3:
            call_args.append(context)
        elif "context" in sig.parameters:
            result = self._exec(params or {}, caller=caller, context=context)
            if asyncio.iscoroutine(result):
                result = await result
            return self._finalize_exec_result(result)
        elif "caller" in sig.parameters:
            result = self._exec(params or {}, caller=caller)
            if asyncio.iscoroutine(result):
                result = await result
            return self._finalize_exec_result(result)

        result = self._exec(*call_args)
        if asyncio.iscoroutine(result):
            result = await result
        return self._finalize_exec_result(result)

    def export(self) -> dict:
        if not self._name:
            raise ValueError("Action requires a name")

        obj = {"id": self._id, "name": self._name}

        if self._description is not None:
            obj["description"] = self._description
        if self._color is not None:
            obj["color"] = self._color
        if self._hidden:
            obj["hidden"] = True
        if self._annotations is not None:
            obj["annotations"] = dict(self._annotations)
        if self._parameters:
            obj["parameters"] = [p.export() for p in self._parameters]
            assert_valid_visible_when_references(obj["parameters"], f'Action "{self._id}"')
        if self._outputs:
            obj["outputs"] = [o.export() for o in self._outputs]
        if self._default_locale is not None:
            obj["defaultLocale"] = self._default_locale
        if self._i18n:
            obj["i18n"] = self._i18n

        return obj
