from .action_parameter import ActionParameter

VALID_OUTPUT_TYPES = ("string", "number", "boolean", "object", "array")


class Action:
    def __init__(self):
        self._id = None
        self._name = None
        self._description = None
        self._parameters: list[ActionParameter] = []
        self._output = None
        self._exec = None

    @property
    def id(self):
        return self._id

    def setId(self, id: str):
        if not isinstance(id, str) or len(id) == 0:
            raise ValueError("Action id must be a non-empty string")
        self._id = id
        return self

    def setName(self, name: str):
        if not isinstance(name, str) or len(name) == 0:
            raise ValueError("Action name must be a non-empty string")
        self._name = name
        return self

    def setDescription(self, description: str):
        if not isinstance(description, str):
            raise ValueError("Action description must be a string")
        self._description = description
        return self

    def addParameter(self, parameter: ActionParameter):
        if not isinstance(parameter, ActionParameter):
            raise TypeError("parameter must be an ActionParameter instance")
        self._parameters.append(parameter)
        return self

    def setParameters(self, parameters: list[ActionParameter]):
        if not isinstance(parameters, list) or not all(isinstance(p, ActionParameter) for p in parameters):
            raise TypeError("parameters must be a list of ActionParameter instances")
        self._parameters = parameters
        return self

    def setOutput(self, output: dict):
        if not isinstance(output, dict) or "type" not in output:
            raise ValueError("output must be a dict with at least a 'type' key")
        if output["type"] not in VALID_OUTPUT_TYPES:
            raise ValueError(f"output type must be one of: {', '.join(VALID_OUTPUT_TYPES)}")
        self._output = dict(output)
        return self

    def setExec(self, fn):
        if not callable(fn):
            raise TypeError("exec must be callable")
        self._exec = fn
        return self

    async def exec(self, params: dict, caller=None):
        if not self._exec:
            raise RuntimeError(f'Action "{self._id}" has no exec function')
        import asyncio
        import inspect
        sig = inspect.signature(self._exec)
        if 'caller' in sig.parameters:
            result = self._exec(params, caller=caller)
        else:
            result = self._exec(params)
        if asyncio.iscoroutine(result):
            return await result
        return result

    def export(self) -> dict:
        if not self._id:
            raise ValueError("Action requires an id")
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
