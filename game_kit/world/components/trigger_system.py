from __future__ import annotations

import math
from typing import Any

class TriggerSystem:
    """Evaluates spatial `TriggerZone` entities and computes effective per-entity modifiers."""

    def __init__(self) -> None:
        self._active_modifiers: dict[str, dict[str, float | str | bool]] = {}
        self._inside_zones: dict[str, set[str]] = {}

    def clear(self) -> None:
        self._active_modifiers.clear()
        self._inside_zones.clear()

    def get_modifiers(self, entity_id: str) -> dict[str, float | str | bool]:
        """Return aggregated trigger modifiers affecting `entity_id` on the current tick."""
        return self._active_modifiers.get(entity_id, {})

    def get_zones_for(self, entity_id: str) -> set[str]:
        """Return IDs of trigger entities currently overlapping `entity_id`."""
        return self._inside_zones.get(entity_id, set())

    def update(self, world: Any) -> None:
        self._active_modifiers.clear()
        self._inside_zones.clear()

        zones = [
            e for e in world.entities
            if not e.destroyed and e.trigger is not None and e.trigger.active
        ]
        if not zones:
            return

        actors = [
            e for e in world.entities
            if not e.destroyed and e.trigger is None and e.info.entity_type != 'effect'
        ]

        for zone_ent in zones:
            tz = zone_ent.trigger
            zx, zy, zz = zone_ent.transform.position
            r2 = tz.radius * tz.radius
            zid = zone_ent.info.entity_id

            for actor in actors:
                if actor is zone_ent or not tz.affects(actor):
                    continue
                ax, ay, az = actor.transform.position
                dx, dy, dz = ax - zx, ay - zy, az - zz
                if (dx * dx + dy * dy + dz * dz) > r2:
                    continue

                aid = actor.info.entity_id
                self._inside_zones.setdefault(aid, set()).add(zid)

                if tz.modifiers:
                    bucket = self._active_modifiers.setdefault(aid, {})
                    for k, v in tz.modifiers.items():
                        if k.endswith('_multiplier') and isinstance(v, (int, float)):
                            prev = float(bucket.get(k, 1.0))  # type: ignore[arg-type]
                            bucket[k] = prev * float(v)
                        elif isinstance(v, (int, float)) and k in bucket and isinstance(bucket[k], (int, float)):
                            bucket[k] = float(bucket[k]) + float(v)  # type: ignore[arg-type]
                        else:
                            bucket[k] = v

__all__ = [
    'TriggerSystem',
]
