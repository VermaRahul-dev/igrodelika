from __future__ import annotations

from typing import TYPE_CHECKING, Any

from ..components.grid_body import GridBody
from ..components.grid_navigator import GridNavigator

if TYPE_CHECKING:
    from ..game_object import GameObject


class GridBuilder:
    """Builds GridBody, GridNavigator, and applies initial grid placement."""

    GRID_KEYS: tuple[str, ...] = ('row', 'col', 'tile_size', 'footprint', 'blocks_cell', 'pushable')
    NAV_KEYS: tuple[str, ...] = ('navigable', 'use_terrain_cost', 'path_algo', 'auto_replan', 'pass_through_allies')

    @classmethod
    def has_grid_spec(cls, cfg: dict[str, Any]) -> bool:
        return any(k in cfg for k in cls.GRID_KEYS)

    @staticmethod
    def build_grid(cfg: dict[str, Any]) -> GridBody:
        raw_fp = cfg.get('footprint')
        fp = (int(raw_fp[0]), int(raw_fp[1])) if isinstance(raw_fp, (list, tuple)) and len(raw_fp) >= 2 else (1, 1)
        raw_solid = cfg.get('solid_cells')
        solid = {(int(c[0]), int(c[1])) for c in raw_solid} if isinstance(raw_solid, (list, tuple)) else None
        speed = float(cfg.get('move_speed') if cfg.get('move_speed') is not None else cfg.get('speed', 4.0))
        return GridBody(
            tile_size=float(cfg.get('tile_size', 1.0)),
            speed=speed,
            blocks_cell=cfg.get('blocks_cell'),
            pushable=bool(cfg.get('pushable', False)),
            footprint=fp,
            solid_cells=solid,
            vision_radius=int(cfg.get('vision_radius', 0)),
            map_name=str(cfg.get('map_name') or cfg.get('map') or 'main'),
            tile_layer=str(cfg.get('layer', 'objects')),
            movement_domain=str(cfg.get('movement_domain', 'ground')),
            submerged=bool(cfg.get('submerged', False)),
            show_route=bool(cfg.get('show_route', False)),
            jump_gravity=float(cfg.get('jump_gravity', -980.0)),
        )

    @classmethod
    def build_navigator(cls, cfg: dict[str, Any], *, grid: GridBody | None) -> GridNavigator | None:
        if not (cfg.get('navigable', False) or any(k in cfg for k in cls.NAV_KEYS[1:])):
            return None
        speed = grid.speed if grid is not None else float(cfg.get('speed', 4.0))
        return GridNavigator(
            speed=speed,
            auto_replan=bool(cfg.get('auto_replan', True)),
            path_algo=str(cfg.get('path_algo', 'astar')),
            path_diagonal=bool(cfg.get('path_diagonal', True)),
            use_terrain_cost=bool(cfg.get('use_terrain_cost', True)),
            allow_unexplored=bool(cfg.get('allow_unexplored', True)),
            use_fog_for_path=bool(cfg.get('use_fog_for_path', True)),
            pass_through_allies=bool(cfg.get('pass_through_allies', False)),
            lookahead=int(cfg.get('lookahead', 2)),
        )

    @staticmethod
    def apply_post_build(obj: GameObject, cfg: dict[str, Any]) -> None:
        if obj.grid is not None and ('row' in cfg or 'col' in cfg):
            obj.grid.teleport(float(cfg.get('row', 0.0)), float(cfg.get('col', 0.0)))
            if obj.transform_start is not None:
                obj.transform_start.set_pos(*obj.transform.position)
            if obj.facing is not None:
                obj.facing.on_attach(obj)
