class ResourceChangeNotifier:
    def __init__(self):
        self._listeners = {}
        self._next_id = 0

    def subscribe(self, listener):
        if not callable(listener):
            raise TypeError("listener must be callable")
        self._next_id += 1
        listener_id = self._next_id
        self._listeners[listener_id] = listener

        def unsubscribe():
            self._listeners.pop(listener_id, None)

        return unsubscribe

    def unsubscribe(self, listener):
        for listener_id, fn in list(self._listeners.items()):
            if fn is listener:
                del self._listeners[listener_id]
                return True
        return False

    def clear(self):
        self._listeners.clear()

    @property
    def size(self):
        return len(self._listeners)

    def notify_change(self, opts=None):
        if opts and opts.get("sync") is False:
            return
        for listener in self._listeners.values():
            listener(opts)
