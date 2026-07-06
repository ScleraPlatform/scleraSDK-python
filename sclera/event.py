from .event_payload_variable import EventPayloadVariable
from .mutable_resource import MutableResource
from .resource_id import parse_resource_ctor_arg, require_resource_id


class Event(MutableResource):
    def __init__(self, arg=None):
        super().__init__()
        opts = parse_resource_ctor_arg(arg)
        self._id = require_resource_id(opts.get("id"), "Event")
        self._name = None
        self._description = None
        self._autoAccept = True
        self._payload_variables = []
        self._client = None
        self._registered_emitters = set()
        self._payload_var_unsubs = {}

        if opts.get("name"):
            self.setName(opts["name"], {"sync": False})
        if opts.get("description") is not None:
            self.setDescription(opts["description"], {"sync": False})
        if opts.get("autoAccept") is not None:
            self.setAutoAccept(opts["autoAccept"], {"sync": False})
        payload_variables = opts.get("payloadVariables") or []
        if payload_variables:
            self.setPayloadVariables(payload_variables, {"sync": False})

    def _bind_payload_variable(self, variable, opts):
        if variable in self._payload_var_unsubs:
            return
        self._payload_var_unsubs[variable] = variable.onChange(
            lambda p_opts: self._notify_change(p_opts or opts)
        )

    def _clear_payload_variable_bindings(self):
        for unsub in self._payload_var_unsubs.values():
            unsub()
        self._payload_var_unsubs.clear()

    def setName(self, name, opts=None):
        self._name = name
        self._notify_change(opts)
        return self

    def setDescription(self, description, opts=None):
        self._description = description
        self._notify_change(opts)
        return self

    def setAutoAccept(self, autoAccept, opts=None):
        self._autoAccept = autoAccept
        self._notify_change(opts)
        return self

    def setPayloadVariables(self, variables, opts=None):
        self._clear_payload_variable_bindings()
        self._payload_variables = variables
        for variable in variables:
            if isinstance(variable, EventPayloadVariable):
                self._bind_payload_variable(variable, opts)
        self._notify_change(opts)
        return self

    def addPayloadVariable(self, variable, opts=None):
        if isinstance(variable, EventPayloadVariable):
            self._bind_payload_variable(variable, opts)
        self._payload_variables.append(variable)
        self._notify_change(opts)
        return self

    @property
    def id(self):
        return self._id

    def _bindClient(self, client):
        self._client = client
        self._registered_emitters.add(None)
        return self

    def _register_emitter(self, client, opts):
        emitter_id = opts.get("emitterId")
        if not emitter_id:
            raise ValueError(f'Event "{self._id}": subdevice emitterId is required')
        self._client = client
        self._registered_emitters.add(emitter_id)
        return self

    def _bindEmitter(self, client, opts):
        return self._register_emitter(client, opts)

    def _unregister_emitter(self, emitter_key):
        self._registered_emitters.discard(emitter_key)
        return self

    @property
    def emitterId(self):
        if len(self._registered_emitters) != 1:
            return None
        return next(iter(self._registered_emitters))

    @property
    def registeredEmitterIds(self):
        return [key for key in self._registered_emitters if key is not None]

    def _resolve_emitter(self, emitter_spec):
        resolved = None

        if emitter_spec is not None:
            if isinstance(emitter_spec, str):
                resolved = emitter_spec
            elif isinstance(emitter_spec, dict) and "emitterId" in emitter_spec:
                resolved = emitter_spec["emitterId"]
            else:
                raise ValueError(
                    f'Event "{self._id}": emitter must be a public emitterId string or a bound Subdevice'
                )
        elif len(self._registered_emitters) == 0:
            raise RuntimeError(
                f'Event "{self._id}" is not registered. Call registerEvents() or add it to a Subdevice on a connected hub.'
            )
        elif len(self._registered_emitters) == 1:
            resolved = next(iter(self._registered_emitters))
        else:
            emitters = ", ".join(str(key) for key in self._registered_emitters)
            raise RuntimeError(
                f'Event "{self._id}" is registered on multiple emitters ({emitters}). Pass the emitter as the 4th argument to emit().'
            )

        if resolved not in self._registered_emitters:
            raise RuntimeError(
                f'Event "{self._id}": emitter "{resolved}" is not in the registered emitter list'
            )

        return resolved

    async def emit(
        self,
        payload,
        targetListenerIds=None,
        targetUserIds=None,
        emitterSpec=None,
        waitForResponse=True,
    ):
        if not self._client:
            raise RuntimeError(
                f'Event "{self._id}" is not registered. Call registerEvents() or add it to a Subdevice on a connected hub.'
            )
        resolved = self._resolve_emitter(emitterSpec)
        emitter_id = None if resolved is None else resolved
        return await self._client.emitEvent(
            self._id,
            payload,
            targetListenerIds,
            targetUserIds,
            emitterId=emitter_id,
            waitForResponse=waitForResponse,
        )

    def export(self) -> dict:
        if not self._name:
            raise ValueError("Event requires a name")

        obj = {
            "id": self._id,
            "name": self._name,
            "autoAccept": self._autoAccept,
        }

        if self._description is not None:
            obj["description"] = self._description

        if self._payload_variables:
            obj["payloadSchema"] = {
                "type": "object",
                "properties": {v.id: v.export() for v in self._payload_variables},
            }

        return obj
