from __future__ import annotations

from dataclasses import dataclass, field
from itertools import count
from typing import Any

_ENTITY_ID_COUNTER: count[int] = count(1)

# entity_type -> (selectable, group_selectable, z_layer, auto_remove)
ENTITY_TYPE_DEFAULTS: dict[str, tuple[bool, bool, int, bool]] = {
    'unit': (True, True, 20, False),
    'building': (True, False, 10, False),
    'resource': (True, False, 10, False),
    'item': (True, False, 15, False),
    'decoration': (False, False, 5, False),
    'effect': (False, False, 30, True),
    'trigger': (False, False, 1, False),
    'projectile': (False, False, 25, False),
}
DEFAULT_TYPE_PRESET: tuple[bool, bool, int, bool] = (False, False, 0, False)

@dataclass(slots=True)
class ObjectInfo:
    """Identity, classification, team affiliation, and UI metadata of a GameObject."""

    entity_id: str = field(default_factory=lambda: f'obj_{next(_ENTITY_ID_COUNTER)}')
    name: str = ''
    kind: str = 'entity'
    entity_type: str = 'unit'
    team: str | None = None
    team_id: int = 0
    tags: set[str] = field(default_factory=set)
    immune_tags: set[str] = field(default_factory=set)

    z_layer: int | None = None
    selectable: bool | None = None
    group_selectable: bool | None = None

    def __post_init__(self) -> None:
        self.entity_id = str(self.entity_id)
        if not self.name:
            self.name = self.entity_id
        self.tags = set(self.tags) if self.tags else set()
        self.immune_tags = set(self.immune_tags) if self.immune_tags else set()

        def_sel, def_group_sel, def_z, _ = ENTITY_TYPE_DEFAULTS.get(
            self.entity_type, DEFAULT_TYPE_PRESET
        )
        if self.selectable is None:
            self.selectable = def_sel
        if self.group_selectable is None:
            self.group_selectable = def_group_sel
        if self.z_layer is None:
            self.z_layer = def_z

__all__ = [
    'ENTITY_TYPE_DEFAULTS',
    'DEFAULT_TYPE_PRESET',
    'ObjectInfo',
]
