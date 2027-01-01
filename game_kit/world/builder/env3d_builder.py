from __future__ import annotations

from typing import TYPE_CHECKING, Any

from .geometry3d_builder import Geometry3DBuilder
from .sky3d_builder import Sky3DBuilder
from .utils import parse_rgba, parse_vec3

if TYPE_CHECKING:
    from ..world import World


class Env3DBuilder:
    """Orchestrates 3D environment setup: sky, point lights, static colliders, and geometry."""

    MESH_COLLIDER_TYPES: frozenset[str] = Geometry3DBuilder.MESH_COLLIDER_TYPES
    add_transformed_colliders = staticmethod(Geometry3DBuilder.add_transformed_colliders)

    @classmethod
    def build(cls, world: World, cfg: dict[str, Any]) -> None:
        if world.environment.mode != '3d':
            return

        env = world.environment
        if 'ground_y' in cfg:
            env.ground_y = float(cfg['ground_y']) if cfg['ground_y'] is not None else None
        if 'gravity' in cfg:
            env.gravity = parse_vec3(cfg['gravity'])

        Sky3DBuilder.build(world, cfg)
        cls._build_lights(world, cfg)
        cls._build_colliders(world, cfg)
        Geometry3DBuilder.build(world, cfg)

    @classmethod
    def _build_lights(cls, world: World, cfg: dict[str, Any]) -> None:
        raw_lights = cfg.get('lights')
        if not isinstance(raw_lights, list):
            return

        from graphic_kit.g3d.light3d import PointLight3D

        for l_cfg in raw_lights:
            if not isinstance(l_cfg, dict):
                continue
            pos = l_cfg.get('position') or l_cfg.get('pos') or (
                l_cfg.get('x', 0.0),
                l_cfg.get('y', 2.0),
                l_cfg.get('z', 0.0),
            )
            col = parse_rgba(l_cfg.get('color'), default=(1.0, 0.9, 0.7, 1.0))
            world.environment.lights.append(
                PointLight3D(
                    x=float(pos[0]),
                    y=float(pos[1]),
                    z=float(pos[2]),
                    color=col,
                    radius=float(l_cfg.get('radius', 8.0)),
                    intensity=float(l_cfg.get('intensity', 1.0)),
                )
            )

    @classmethod
    def _build_colliders(cls, world: World, cfg: dict[str, Any]) -> None:
        raw_cols = cfg.get('colliders')
        add_static = getattr(world.collision, 'add_static_collider', None)
        if not isinstance(raw_cols, list) or not callable(add_static):
            return

        for c_cfg in raw_cols:
            if not isinstance(c_cfg, dict):
                continue
            if 'min' in c_cfg and 'max' in c_cfg:
                mn, mx = c_cfg['min'], c_cfg['max']
                add_static(mn[0], mn[1], mn[2], mx[0], mx[1], mx[2])
            elif 'position' in c_cfg and 'size' in c_cfg:
                pos, sz = c_cfg['position'], c_cfg['size']
                hx, hy, hz = float(sz[0]) * 0.5, float(sz[1]) * 0.5, float(sz[2]) * 0.5
                add_static(
                    float(pos[0]) - hx, float(pos[1]) - hy, float(pos[2]) - hz,
                    float(pos[0]) + hx, float(pos[1]) + hy, float(pos[2]) + hz,
                )
