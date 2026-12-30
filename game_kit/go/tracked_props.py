from __future__ import annotations

from collections.abc import Callable, Iterator, MutableMapping
from typing import Any


class TrackedProps(MutableMapping[str, Any]):
    """Reactive dictionary wrapper that invokes a dirty callback on any mutation.

    Used by `GameObject.props` to store arbitrary gameplay attributes (e.g. `hp`,
    `ammo`, `direction`, `fire_cooldown`) while automatically notifying the owner's
    dirty-flag system whenever a key is added, modified, or removed.

    Usage::

        def on_dirty(mask: int) -> None:
            print(f'Dirty mask triggered: {mask}')

        props = TrackedProps(on_dirty=on_dirty, dirty_mask=8, initial={'hp': 100})
        props['hp'] -= 25           # triggers on_dirty(8)
        props.update(shield=50)     # triggers on_dirty(8)
        raw_copy = props.copy()     # returns a plain detached dict
    """

    __slots__ = ('_on_dirty', '_dirty_mask', '_data')

    def __init__(
        self,
        on_dirty: Callable[[int], None] | None = None,
        *,
        dirty_mask: int = 8,
        initial: dict[str, Any] | None = None,
    ) -> None:
        self._on_dirty: Callable[[int], None] | None = on_dirty
        self._dirty_mask: int = int(dirty_mask)
        self._data: dict[str, Any] = dict(initial) if initial else {}

    def _notify(self) -> None:
        if self._on_dirty is not None:
            self._on_dirty(self._dirty_mask)

    def __getitem__(self, key: str) -> Any:
        return self._data[key]

    def __setitem__(self, key: str, value: Any) -> None:
        self._data[key] = value
        self._notify()

    def __delitem__(self, key: str) -> None:
        del self._data[key]
        self._notify()

    def __iter__(self) -> Iterator[str]:
        return iter(self._data)

    def __len__(self) -> int:
        return len(self._data)

    def __contains__(self, key: object) -> bool:
        return key in self._data

    def __repr__(self) -> str:
        return f'TrackedProps({self._data!r})'

    def clear(self) -> None:
        if self._data:
            self._data.clear()
            self._notify()

    def pop(self, key: str, *args: Any) -> Any:
        had_key = key in self._data
        result = self._data.pop(key, *args)
        if had_key:
            self._notify()
        return result

    def popitem(self) -> tuple[str, Any]:
        result = self._data.popitem()
        self._notify()
        return result

    def setdefault(self, key: str, default: Any = None) -> Any:
        if key not in self._data:
            self._data[key] = default
            self._notify()
            return default
        return self._data[key]

    def update(self, *args: Any, **kwargs: Any) -> None:
        self._data.update(*args, **kwargs)
        self._notify()

    def copy(self) -> dict[str, Any]:
        return self._data.copy()


__all__ = [
    'TrackedProps',
]
