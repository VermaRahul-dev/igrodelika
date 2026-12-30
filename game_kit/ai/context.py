from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import Any

from game_kit.world.protocols import WorldCommand


@dataclass(slots=True)
class AIContext:
    """Per-entity perception snapshot, personal memory, and team shared knowledge."""

    owner: Any
    world: Any
    dt: float = 0.0

    # --- Perception & Environment Modifiers ---
    vision_radius: float = 8.0
    visible_enemies: list[Any] = field(default_factory=list)
    visible_allies: list[Any] = field(default_factory=list)
    nearest_enemy: Any = None
    dist_to_target: float = math.inf
    in_hazard: bool = False
    modifiers: dict[str, float | str | bool] = field(default_factory=dict)

    # --- Personal & Shared Squad Memory ---
    memory: dict[str, Any] = field(default_factory=dict)
    commands: list[WorldCommand] = field(default_factory=list)

    @property
    def has_target(self) -> bool:
        return self.nearest_enemy is not None and not self.nearest_enemy.destroyed

    @property
    def team_memory(self) -> dict[str, Any]:
        """Shared knowledge dictionary scoped to the owner's team."""
        if self.world is None:
            return self.memory
        tid = self.owner.info.team_id
        team_cfg = self.world.teams.get_team(tid)
        if team_cfg is None:
            return self.memory
        return team_cfg.resources  # type: ignore[return-value]

    def emit(self, command: WorldCommand) -> None:
        """Queue a `WorldCommand` to be executed by `World`."""
        self.commands.append(command)

    def refresh_sensors(self, dt: float) -> None:
        """Update visible enemies/allies, effective vision radius, and active trigger modifiers."""
        self.dt = float(dt)
        self.commands.clear()
        self.visible_enemies.clear()
        self.visible_allies.clear()
        self.nearest_enemy = None
        self.dist_to_target = math.inf

        if self.world is None:
            return

        oid = self.owner.info.entity_id
        self.modifiers = dict(self.world.triggers.get_modifiers(oid))
        self.in_hazard = bool(self.modifiers.get('hazard') or self.owner.props.get('active_hazard'))

        base_vis = float(
            self.owner.grid.vision_radius
            if self.owner.grid is not None and self.owner.grid.vision_radius > 0
            else self.owner.props.get('vision_radius', 8.0)
        )
        env_mult = self.world.environment.visibility_factor
        zone_mult = float(self.modifiers.get('vision_multiplier', 1.0))  # type: ignore[arg-type]
        self.vision_radius = max(1.0, base_vis * env_mult * zone_mult)

        ox, oy, oz = self.owner.transform.position
        r2 = self.vision_radius * self.vision_radius
        my_team = self.owner.info.team_id

        for other in self.world.entities:
            if other is self.owner or other.destroyed or other.info.entity_type != 'unit':
                continue
            tx, ty, tz = other.transform.position
            d2 = (tx - ox) ** 2 + (ty - oy) ** 2 + (tz - oz) ** 2
            if d2 > r2:
                continue

            other_team = other.info.team_id
            if self.world.teams.are_enemies(my_team, other_team):
                self.visible_enemies.append(other)
                dist = math.sqrt(d2)
                if self.dist_to_target > dist:
                    self.dist_to_target = dist
                    self.nearest_enemy = other
            elif self.world.teams.are_allies(my_team, other_team):
                self.visible_allies.append(other)


__all__ = [
    'AIContext',
]

