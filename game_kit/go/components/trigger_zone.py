from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

@dataclass(slots=True)
class TriggerZone:
    """Spatial volume modifying local environment/stats or emitting events for entities inside."""

    radius: float = 2.0
    modifiers: dict[str, float | str | bool] = field(default_factory=dict)
    affect_teams: set[str] | None = None
    ignore_tags: set[str] = field(default_factory=set)
    active: bool = True

    def affects(self, target: Any) -> bool:
        if not self.active:
            return False
        info = target.info
        if self.ignore_tags and (info.tags & self.ignore_tags):
            return False
        if self.affect_teams is not None and info.team not in self.affect_teams:
            return False
        return True

__all__ = [
    'TriggerZone',
]
