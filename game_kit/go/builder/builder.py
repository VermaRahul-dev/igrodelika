# game_kit/go/builder/object_builder.py
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from ..game_object import GameObject
from .behavior_builder import BehaviorBuilder
from .core_builder import CoreBuilder
from .grid_builder import GridBuilder
from .physics_builder import PhysicsBuilder
from .utils import parse_tint
from .visual_builder import VisualBuilder


class GameObjectBuilder:
    """Unified declarative builder constructing `GameObject` instances for 2D, tile, and 3D worlds."""

    _CUSTOM_BUILDERS: dict[str, Callable[..., GameObject]] = {}
    _TEXTURE_COLLIDER_CACHE = PhysicsBuilder._TEXTURE_COLLIDER_CACHE

    @classmethod
    def register(cls, entity_type: str, builder_fn: Callable[..., GameObject]) -> None:
        cls._CUSTOM_BUILDERS[str(entity_type).strip().lower()] = builder_fn

    @classmethod
    def clear_cache(cls) -> None:
        PhysicsBuilder.clear_cache()

    @classmethod
    def build(cls, spec: dict[str, Any], **overrides: Any) -> GameObject:
        cfg: dict[str, Any] = dict(spec)
        if overrides:
            cfg.update(overrides)

        if cfg.get('is_effect') and 'entity_type' not in cfg:
            cfg['entity_type'] = 'effect'

        entity_type = str(cfg.get('entity_type') or '').strip().lower()
        custom = cls._CUSTOM_BUILDERS.get(entity_type)
        if custom is not None:
            return custom(cfg)

        is_3d = bool(cfg.get('is_3d', False) or cfg.get('model') is not None)
        is_grid = GridBuilder.has_grid_spec(cfg)

        info = CoreBuilder.build_info(cfg)
        transform = CoreBuilder.build_transform(cfg, is_3d=is_3d)
        visual2d = VisualBuilder.build_2d(cfg) if (not is_3d or 'visuals' in cfg or 'assets' in cfg) else None
        visual3d = VisualBuilder.build_3d(cfg) if is_3d else None
        physics = PhysicsBuilder.build(cfg, is_3d=is_3d, visual2d=visual2d)
        grid = GridBuilder.build_grid(cfg) if is_grid else None
        navigator = GridBuilder.build_navigator(cfg, grid=grid)
        facing = CoreBuilder.build_facing(cfg)
        audio = BehaviorBuilder.build_audio(cfg)
        ai = BehaviorBuilder.build_ai(cfg)
        trigger = BehaviorBuilder.build_trigger(cfg)
        camera = CoreBuilder.build_camera(cfg, is_3d=is_3d)

        obj = GameObject(
            info=info,
            transform=transform,
            physics=physics,
            grid=grid,
            navigator=navigator,
            visual2d=visual2d,
            visual3d=visual3d,
            facing=facing,
            audio=audio,
            camera=camera,
            ai=ai,
            trigger=trigger,
            lifetime=float(cfg['lifetime']) if cfg.get('lifetime') is not None else None,
            auto_remove=bool(cfg['auto_remove']) if 'auto_remove' in cfg else None,
        )

        GridBuilder.apply_post_build(obj, cfg)
        VisualBuilder.apply_post_build(obj, cfg)

        if bool(cfg.get('auto_collider', True)):
            PhysicsBuilder.apply_auto_collider(obj, cfg.get('collider'))

        raw_props = cfg.get('props')
        if isinstance(raw_props, dict) and raw_props:
            obj.props = raw_props

        return obj

    # Обратная совместимость для внутренних хелперов
    _parse_tint = staticmethod(parse_tint)


__all__ = [
    'GameObjectBuilder',
]
