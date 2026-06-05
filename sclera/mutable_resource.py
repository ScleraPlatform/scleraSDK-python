from .resource_change_notifier import ResourceChangeNotifier


class MutableResource:
    def __init__(self):
        self._notifier = ResourceChangeNotifier()

    def onChange(self, listener):
        return self._notifier.subscribe(listener)

    def offChange(self, listener):
        return self._notifier.unsubscribe(listener)

    def _notify_change(self, opts=None):
        self._notifier.notify_change(opts)
