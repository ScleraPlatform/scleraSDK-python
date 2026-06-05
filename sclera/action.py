import asyncio
import inspect

from .action_parameter import ActionParameter
from .mutable_resource import MutableResource
from .resource_id import parse_resource_ctor_arg, require_resource_id

VALID_OUTPUT_TYPES = ("string", "number", "boolean", "object", "array")


class Action(MutableResource):
    def __init__(self, arg=None):
        super().__init__()
        opts = parse_resource_ctor_arg(arg)
        self._id = require_resource_id(opts.get("id"), "Action")
        self._name = None
        self._description = None
        self._parameters = []
        self._output = None
        self._exec = None
        self._parameter_unsubs = {}

        if opts.get("name"):
            self.setName(opts["name"], {"sync": False})
        if opts.get("description") is not None:
            self.setDescription(opts["description"], {"sync": False})
        if opts.get("output") is not None:
            self.setOutput(opts["output"], {"sync": False})
        if opts.get("exec"):
            self.setExec(opts["exec"])
        for parameter in opts.get("parameters") or []:
            self.addParameter(parameter, {"sync": False})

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

    def setOutput(self, output, opts=None):
        if not isinstance(output, dict) or "type" not in output:
            raise ValueError("output must be a dict with at least a 'type' key")
        if output["type"] not in VALID_OUTPUT_TYPES:
            raise ValueError(f"output type must be one of: {', '.join(VALID_OUTPUT_TYPES)}")
        self._output = dict(output)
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
                return await result
            return result
        elif "caller" in sig.parameters:
            result = self._exec(params or {}, caller=caller)
            if asyncio.iscoroutine(result):
                return await result
            return result

        result = self._exec(*call_args)
        if asyncio.iscoroutine(result):
            return await result
        return result

    def export(self) -> dict:
        if not self._name:
            raise ValueError("Action requires a name")

        obj = {"id": self._id, "name": self._name}

        if self._description is not None:
            obj["description"] = self._description
        if self._parameters:
            obj["parameters"] = [p.export() for p in self._parameters]
        if self._output:
            obj["output"] = self._output

        return obj
