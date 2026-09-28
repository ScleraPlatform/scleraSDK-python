import json
import re

from .mutable_resource import MutableResource

NAME_RE = re.compile(r"^[a-zA-Z0-9._-]{1,128}$")
MAX_ITEMS = 1000
MAX_SERIALIZED_BYTES = 256 * 1024


class Collection(MutableResource):
    """A named, versioned list of items published ahead of time so the flow
    editor can populate an `optionsFrom` dropdown without ever asking the
    device while editing (plan v2.3 §1.3). Add to a Subdevice with
    ``subdevice.addCollection(collection)``.

    ::

        channels = Collection("channels", name="Canales", key="id")
        subdevice.addCollection(channels)
        channels.set([{"id": c.id, "name": c.name, "kind": kind_of(c)} for c in guild.channels])
        # ...on a live update:
        channels.upsert({"id": c.id, "name": c.name, "kind": kind_of(c)})
        channels.remove(c.id)

    No personal data: collections are visible to anyone editing flows for
    this subdevice's owner. Channels/roles/rewards/scenes are fine; users,
    emails, follower lists etc. are not (use a socket/string param instead).
    """

    def __init__(self, collection_id, name=None, item_schema=None, key="id", items=None):
        """
        :param collection_id: Stable collection id (referenced by optionsFrom.collection).
        :param name: Human-readable label (e.g. "Canales"). Distinct from collection_id above.
        :param item_schema: Optional JSON Schema (draft-07) describing each item's shape.
        :param key: Item field used as identity for upsert/remove. Defaults to "id".
        :param items: Initial items.
        """
        super().__init__()
        if not isinstance(collection_id, str) or not NAME_RE.match(collection_id):
            raise ValueError(f"Collection id must match {NAME_RE.pattern}")
        self._id = collection_id
        self._display_name = name
        self._item_schema = item_schema
        self._key = key or "id"
        self._items = {}
        self._order = []
        self._version = 0
        if items is not None:
            self.set(items, {"sync": False})

    @property
    def id(self):
        return self._id

    @property
    def version(self):
        return self._version

    @property
    def items(self):
        return [self._items[k] for k in self._order]

    def _key_of(self, item):
        if not isinstance(item, dict):
            raise ValueError(f'Collection "{self._id}": items must be dicts')
        k = item.get(self._key)
        if k is None:
            raise ValueError(f'Collection "{self._id}": item is missing key field "{self._key}"')
        return str(k)

    def _assert_within_limits(self):
        if len(self._order) > MAX_ITEMS:
            raise ValueError(
                f'Collection "{self._id}" has {len(self._order)} items, '
                f"exceeds the {MAX_ITEMS}-item soft limit"
            )
        try:
            size = len(json.dumps(self.items).encode("utf-8"))
        except (TypeError, ValueError):
            size = 0
        if size > MAX_SERIALIZED_BYTES:
            raise ValueError(
                f'Collection "{self._id}" is {size} bytes, '
                f"exceeds the {MAX_SERIALIZED_BYTES}-byte soft limit"
            )

    def _bump(self, opts):
        self._version += 1
        self._notify_change(opts)

    def set(self, items, opts=None):
        """Replace the entire collection contents."""
        if not isinstance(items, list):
            raise ValueError(f'Collection "{self._id}": items must be a list')
        next_items = {}
        order = []
        for item in items:
            k = self._key_of(item)
            if k in next_items:
                raise ValueError(f'Collection "{self._id}": duplicate item key "{k}"')
            next_items[k] = item
            order.append(k)
        self._items = next_items
        self._order = order
        self._assert_within_limits()
        self._bump(opts)
        return self

    def upsert(self, item, opts=None):
        """Insert or update a single item (matched by its key field)."""
        k = self._key_of(item)
        if k not in self._items:
            self._order.append(k)
        self._items[k] = item
        self._assert_within_limits()
        self._bump(opts)
        return self

    def remove(self, key_or_item, opts=None):
        """Remove a single item by key (or by passing the item itself)."""
        k = self._key_of(key_or_item) if isinstance(key_or_item, dict) else str(key_or_item)
        if k in self._items:
            del self._items[k]
            self._order = [existing for existing in self._order if existing != k]
            self._bump(opts)
        return self

    def clear(self, opts=None):
        """Remove every item."""
        if not self._items:
            return self
        self._items = {}
        self._order = []
        self._bump(opts)
        return self

    def export(self) -> dict:
        result = {}
        if self._display_name is not None:
            result["name"] = self._display_name
        if self._item_schema is not None:
            result["itemSchema"] = self._item_schema
        result["items"] = self.items
        result["version"] = self._version
        return result
