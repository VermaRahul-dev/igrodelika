from __future__ import annotations

from dataclasses import dataclass, field
import random
from typing import Any


@dataclass(slots=True)
class WaveSpawner:
    """Declarative wave/periodic entity spawner configured from `.world` manifest metadata."""

    prefab: str = 'enemy'
    total_count: int = 0
    max_active: int = 4
    interval: float = 2.5
    spawn_points: list[tuple[float, ...]] = field(default_factory=list)
    is_grid: bool = True
    team_filter: str = 'enemy'
    enabled: bool = True

    remaining: int = field(init=False)
    timer: float = field(default=0.4, init=False)

    def __post_init__(self) -> None:
        self.remaining = max(0, int(self.total_count))

    def reset(self) -> None:
        self.remaining = max(0, int(self.total_count))
        self.timer = 0.4

    def update(self, dt: float, world: Any) -> Any | None:
        if not self.enabled or not self.spawn_points or 1 > self.remaining:
            return None

        active = sum(
            1 for e in world.entities
            if not e.destroyed and e.info.team == self.team_filter and e.info.entity_type == 'unit'
        )
        if active >= self.max_active:
            return None

        self.timer -= dt
        if self.timer > 0.0:
            return None

        points = list(self.spawn_points)
        random.shuffle(points)
        for pt in points:
            if self._is_point_free(pt, world):
                self.remaining -= 1
                self.timer = self.interval
                if self.is_grid:
                    return world.spawn_entity(self.prefab, row=float(pt[0]), col=float(pt[1]))
                pos = (float(pt[0]), float(pt[1]), float(pt[2]) if len(pt) >= 3 else 0.0)
                return world.spawn_entity(self.prefab, position=pos)
        return None

    def _is_point_free(self, pt: tuple[float, ...], world: Any) -> bool:
        if self.is_grid:
            pr, pc = float(pt[0]), float(pt[1])
            r, c = int(round(pr)), int(round(pc))
            if world.entities.is_cell_blocked(r, c):
                return False
            for e in world.entities:
                if e.destroyed or e.grid is None or e.info.entity_type != 'unit':
                    continue
                if abs(float(e.grid.row) - pr) < 0.95 and abs(float(e.grid.col) - pc) < 0.95:
                    return False
            return True

        px, py = float(pt[0]), float(pt[1])
        pz = float(pt[2]) if len(pt) >= 3 else 0.0
        for e in world.entities:
            if e.destroyed or e.info.entity_type != 'unit':
                continue
            ex, ey, ez = e.transform.position
            dist_sq = (ex - px) ** 2 + (ey - py) ** 2 + (ez - pz) ** 2
            if dist_sq < 0.85:
                return False
        return True


class SpawnerSystem:
    """Manages one or multiple `WaveSpawner` controllers attached to a `World`."""

    def __init__(self) -> None:
        self.spawners: list[WaveSpawner] = []

    def clear(self) -> None:
        self.spawners.clear()

    def add(self, spawner: WaveSpawner) -> WaveSpawner:
        self.spawners.append(spawner)
        return spawner

    def reset_all(self) -> None:
        for sp in self.spawners:
            sp.reset()

    @property
    def total_remaining(self) -> int:
        return sum(sp.remaining for sp in self.spawners)

    def update(self, dt: float, world: Any) -> None:
        for sp in self.spawners:
            sp.update(dt, world)


__all__ = [
    'WaveSpawner',
    'SpawnerSystem',
]
