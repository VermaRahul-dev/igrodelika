from __future__ import annotations

from typing import TYPE_CHECKING, Any

from ..components.spawner_system import WaveSpawner

if TYPE_CHECKING:
    from ..world import World


class SpawnerBuilder:
    """Builds WaveSpawner instances from legacy enemy_spawns or declarative spawners list."""

    @classmethod
    def build(cls, world: World, cfg: dict[str, Any]) -> None:
        if 'enemy_spawns' in cfg and 'total_enemies' in cfg:
            points = [tuple(float(v) for v in pt) for pt in cfg.get('enemy_spawns') or ()]
            prefab = str(cfg.get('enemy_prefab') or ('enemy_tank' if 'enemy_tank' in world.object_types else 'enemy'))
            world.spawners.add(
                WaveSpawner(
                    prefab=prefab,
                    total_count=int(cfg.get('total_enemies', 0)),
                    max_active=int(cfg.get('max_active_enemies', 4)),
                    interval=float(cfg.get('spawn_interval', 2.5)),
                    spawn_points=points,
                    is_grid=world.environment.mode in ('tile', 'topdown') or 'rows' in cfg,
                )
            )

        for sp_cfg in cfg.get('spawners') or ():
            if not isinstance(sp_cfg, dict):
                continue
            points = [tuple(float(v) for v in pt) for pt in sp_cfg.get('points') or ()]
            world.spawners.add(
                WaveSpawner(
                    prefab=str(sp_cfg.get('prefab', 'enemy')),
                    total_count=int(sp_cfg.get('total_count', 10)),
                    max_active=int(sp_cfg.get('max_active', 4)),
                    interval=float(sp_cfg.get('interval', 2.5)),
                    spawn_points=points,
                    is_grid=bool(sp_cfg.get('is_grid', 'rows' in cfg)),
                    team_filter=str(sp_cfg.get('team', 'enemy')),
                )
            )
