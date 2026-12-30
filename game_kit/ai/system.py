from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .context import AIContext


@dataclass(slots=True)
class AIComponent:
    """Entity component binding one or more compiled AI blueprints with a personal `AIContext`."""

    blueprints: list[Any] = field(default_factory=list)
    enabled: bool = True
    tick_interval: float = 0.0

    _ctx: AIContext | None = field(default=None, init=False, repr=False)
    _accum: float = field(default=0.0, init=False, repr=False)

    def on_attach(self, owner: Any) -> None:
        self._ctx = AIContext(owner=owner, world=None)

    def update(self, owner: Any, dt: float, world: Any = None) -> None:
        if not self.enabled or not self.blueprints:
            return
        if self._ctx is None:
            self._ctx = AIContext(owner=owner, world=world)
        else:
            self._ctx.world = world

        self._accum += dt
        if self.tick_interval > self._accum:
            return
        step_dt = self._accum
        self._accum = 0.0

        self._ctx.refresh_sensors(step_dt)
        for bp in self.blueprints:
            bp.tick(owner, self._ctx)

        if world is not None and self._ctx.commands:
            for cmd in self._ctx.commands:
                world.send_command(cmd)


class AISystem:
    """World-level coordinator managing global AI pause and shared tactical updates."""

    def __init__(self, *, enabled: bool = True) -> None:
        self.enabled: bool = bool(enabled)

    def update(self, dt: float, world: Any) -> None:
        if not self.enabled:
            return
        # Unit-level AIComponent runs inside entity.update(dt, world);
        # AISystem is the hook for squad/global tactical coordination if needed.


__all__ = [
    'AIComponent',
    'AISystem',
]

