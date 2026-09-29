from .event_payload_variable import EventPayloadVariable
from .event_parameter import EventParameter
from .event_parameter_match import match_values_from_payload
from .output_schema_validate import validate_event_payload
from .mutable_resource import MutableResource
from .resource_id import parse_resource_ctor_arg, require_resource_id
from .i18n import assert_valid_default_locale, assert_valid_translation, assert_within_limits


class Event(MutableResource):
    def __init__(self, arg=None):
        super().__init__()
        opts = parse_resource_ctor_arg(arg)
        self._id = require_resource_id(opts.get("id"), "Event")
        self._name = None
        self._description = None
        self._autoAccept = True
        self._payload_variables = []
        self._parameters = []
        self._client = None
        self._registered_emitters = set()
        self._payload_var_unsubs = {}
        self._param_unsubs = {}
        self._default_locale = None
        self._i18n = {}

        if opts.get("name"):
            self.setName(opts["name"], {"sync": False})
        if opts.get("description") is not None:
            self.setDescription(opts["description"], {"sync": False})
        if opts.get("autoAccept") is not None:
            self.setAutoAccept(opts["autoAccept"], {"sync": False})
        payload_variables = opts.get("payloadVariables") or []
        if payload_variables:
            self.setPayloadVariables(payload_variables, {"sync": False})
        parameters = opts.get("parameters") or []
        if parameters:
            self.setParameters(parameters, {"sync": False})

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

    def _bind_parameter(self, parameter, opts):
        if parameter in self._param_unsubs:
            return
        self._param_unsubs[parameter] = parameter.onChange(
            lambda p_opts: self._notify_change(p_opts or opts)
        )

    def _clear_parameter_bindings(self):
        for unsub in self._param_unsubs.values():
            unsub()
        self._param_unsubs.clear()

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

    def setParameters(self, parameters, opts=None):
        self._clear_parameter_bindings()
        self._parameters = parameters
        for parameter in parameters:
            if isinstance(parameter, EventParameter):
                self._bind_parameter(parameter, opts)
        self._notify_change(opts)
        return self

    def addParameter(self, parameter, opts=None):
        if isinstance(parameter, EventParameter):
            self._bind_parameter(parameter, opts)
        self._parameters.append(parameter)
        self._notify_change(opts)
        return self

    @property
    def id(self):
        return self._id

    @property
    def parameters(self):
        return list(self._parameters)

    def setDefaultLocale(self, locale, opts=None):
        """Locale that name/description/payload/parameter/enum base text is
        written in. Purely documentary; defaults to "en" server-side when
        omitted."""
        assert_valid_default_locale(locale, f'Event "{self._id}"')
        self._default_locale = locale
        self._notify_change(opts)
        return self

    def _allowed_ids(self):
        return {
            "payload_ids": {v.id for v in self._payload_variables},
            "parameter_ids": {p.id for p in self._parameters},
            "enum_parameter_ids": {p.id for p in self._parameters if p.type == "enum"},
        }

    def setTranslations(self, translations, opts=None):
        """Replace the whole i18n annex with `translations` (keyed by
        locale). Validates that every referenced payload/parameter/enum id
        actually exists on this event."""
        if not isinstance(translations, dict):
            raise ValueError(f'Event "{self._id}": translations must be a dict keyed by locale')
        ids = self._allowed_ids()
        next_i18n = {}
        for locale, translation in translations.items():
            next_i18n[locale] = assert_valid_translation(
                locale,
                translation,
                allowed_groups=["name", "description", "payload", "parameters", "enumValues"],
                label=f'Event "{self._id}"',
                **ids,
            )
        assert_within_limits(next_i18n, f'Event "{self._id}"')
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

    def _emit_options(self, payload, arg2, arg3, arg4):
        if isinstance(arg2, dict) and not isinstance(arg2, list):
            # Distinguish options object from accidental plain dict used as targetListenerIds
            # Options keys: match, targetListenerIds, targetUserIds, emitter, emitterSpec
            keys = set(arg2.keys())
            option_keys = {"match", "targetListenerIds", "targetUserIds", "emitter", "emitterSpec"}
            if keys & option_keys or "match" in arg2:
                return {
                    "payload": payload,
                    "match": arg2.get("match"),
                    "targetListenerIds": arg2.get("targetListenerIds"),
                    "targetUserIds": arg2.get("targetUserIds"),
                    "emitterSpec": arg2.get("emitter") or arg2.get("emitterSpec") or arg3,
                }
        return {
            "payload": payload,
            "targetListenerIds": arg2,
            "targetUserIds": arg3,
            "emitterSpec": arg4,
        }

    async def emit(
        self,
        payload=None,
        targetListenerIds=None,
        targetUserIds=None,
        emitterSpec=None,
        waitForResponse=True,
        **kwargs,
    ):
        if payload is None:
            payload = {}
        if not self._client:
            raise RuntimeError(
                f'Event "{self._id}" is not registered. Call registerEvents() or add it to a Subdevice on a connected hub.'
            )

        # Support emit(payload, { match, ... })
        opts = self._emit_options(payload, targetListenerIds, targetUserIds, emitterSpec)
        if kwargs.get("match") is not None:
            opts["match"] = kwargs["match"]
        if kwargs.get("waitForResponse") is not None:
            waitForResponse = kwargs["waitForResponse"]

        resolved = self._resolve_emitter(opts.get("emitterSpec"))
        emitter_id = None if resolved is None else resolved

        target_ids = opts.get("targetListenerIds")
        target_users = opts.get("targetUserIds")
        if opts.get("match") is not None:
            target_ids = self._client._resolveListenersForMatch(
                self._id, opts["match"], emitterId=emitter_id
            )
            if opts.get("targetUserIds") is None:
                target_users = None

        exported = self.export()
        validate_event_payload(opts["payload"], exported.get("payloadSchema"))

        return await self._client.emitEvent(
            self._id,
            opts["payload"],
            target_ids,
            target_users,
            emitterId=emitter_id,
            waitForResponse=waitForResponse,
        )

    async def emitMatching(self, payload=None, emitterSpec=None, waitForResponse=True):
        if payload is None:
            payload = {}
        schema = self.export().get("parameterSchema")
        match = match_values_from_payload(payload, schema)
        return await self.emit(
            payload,
            {"match": match, "emitter": emitterSpec},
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

        if self._parameters:
            obj["parameterSchema"] = {
                "type": "object",
                "properties": {p.id: p.export() for p in self._parameters},
            }

        if self._default_locale is not None:
            obj["defaultLocale"] = self._default_locale
        if self._i18n:
            obj["i18n"] = self._i18n

        return obj
