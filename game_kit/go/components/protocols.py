from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

@runtime_checkable
class Attachable(Protocol):
    def on_attach(self, owner: Any) -> None: ...

@runtime_checkable
class Detachable(Protocol):
    def on_detach(self, owner: Any) -> None: ...

@runtime_checkable
class Updatable(Protocol):
    def update(self, owner: Any, dt: float, world: Any = None) -> None: ...

__all__ = [
    'Attachable',
    'Detachable',
    'Updatable',
]
