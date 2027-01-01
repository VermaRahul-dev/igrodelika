from __future__ import annotations

import math
from typing import TYPE_CHECKING, Any

from .utils import parse_rgba

if TYPE_CHECKING:
    from ..world import World


class Geometry3DBuilder:
    """Builds procedural/static 3D scene geometry and registers transformed colliders."""

    MESH_COLLIDER_TYPES: frozenset[str] = frozenset({'mountain', 'terrain', 'hill', 'slope', 'ramp'})

    @classmethod
    def build(cls, world: World, cfg: dict[str, Any]) -> None:
        if world.environment.mode != '3d':
            return

        raw_geom = cfg.get('geometry')
        if not isinstance(raw_geom, list):
            return

        from asset_kit.manager.asset_manager import AssetManager
        from graphic_kit.g3d.factories import ModelFactory
        from math_kit import Transform

        mgr = AssetManager.default()
        env = world.environment

        for g_cfg in raw_geom:
            if not isinstance(g_cfg, dict):
                continue
            item = dict(g_cfg)
            kind = str(item.get('type', 'wall')).strip().lower()

            tex = item.get('texture')
            if isinstance(tex, str) and tex.strip():
                tex = mgr.resolve_visual(tex.strip())

            bark_tex = item.get('bark_texture')
            if isinstance(bark_tex, str) and bark_tex.strip():
                bark_tex = mgr.resolve_visual(bark_tex.strip())

            sh = item.get('shader')
            if isinstance(sh, str) and sh.strip():
                sh = mgr.load_shader(sh.strip())
            elif sh is None and kind in ('grass', 'grass_patch', 'meadow'):
                sh = mgr.load_shader('grass')

            color = parse_rgba(item.get('color'))
            pos = tuple(float(v) for v in item.get('position', (0.0, 0.0, 0.0))[:3])
            rot_y = float(item.get('rot_y', item.get('angle', 0.0)))
            scale = float(item.get('scale', 1.0))

            sampler = cls._make_surface_sampler(world, item, pos)
            model, auto_cols = ModelFactory.build_geometry(
                item,
                texture=tex,
                bark_texture=bark_tex,
                shader=sh,
                surface_sampler=sampler,
                color=color,
            )

            if model is not None:
                env.static_models.append((model, pos, scale, rot_y, (0.0, 0.0, 0.0)))
                if bool(item.get('solid', True)):
                    tf = Transform(x=pos[0], y=pos[1], z=pos[2], ry=rot_y, sx=scale, sy=scale, sz=scale)
                    cls._register_model_collider(world, item, model, auto_cols, tf, pos, rot_y, scale)

    @staticmethod
    def _make_surface_sampler(world: World, item: dict[str, Any], pos: tuple[float, float, float]) -> Any:
        conform_mode = str(item.get('conform', '')).strip().lower()
        if conform_mode not in ('surface', 'top'):
            return None

        from game_kit.worlds.world3d.samplers.surface_sampler import SurfaceSampler3D

        px0, py0, pz0 = pos
        max_slope = float(item.get('max_slope', 48.0))

        def _sample(xs: Any, zs: Any) -> Any:
            ys_w, valid = SurfaceSampler3D.sample_heights(
                world, xs + px0, zs + pz0, mode=conform_mode, max_slope_deg=max_slope
            )
            return ys_w - py0, valid

        return _sample

    @classmethod
    def _register_model_collider(
        cls,
        world: World,
        item: dict[str, Any],
        model: Any,
        auto_cols: Any,
        tf: Any,
        pos: tuple[float, float, float],
        rot_y: float,
        scale: float,
    ) -> None:
        if not hasattr(world.collision, 'add_static_mesh_collider'):
            return

        col_mode = str(item.get('collider', 'aabb')).lower()
        if col_mode == 'mesh':
            world.collision.add_static_mesh_collider(model, tf)
        elif auto_cols and hasattr(world.collision, 'add_static_collider'):
            cls.add_transformed_colliders(world, auto_cols, pos=pos, rot_y=rot_y, scale=scale)
        elif getattr(model, 'bounding', None) is not None and hasattr(world.collision, 'add_static_collider'):
            b = model.bounding
            cls.add_transformed_colliders(
                world,
                [(b[0], b[1], b[2], b[3], b[4], b[5])],
                pos=pos,
                rot_y=rot_y,
                scale=scale,
            )

    @staticmethod
    def add_transformed_colliders(
        world: Any,
        boxes: list[tuple[float, float, float, float, float, float]],
        *,
        pos: tuple[float, float, float],
        rot_y: float = 0.0,
        scale: float = 1.0,
    ) -> None:
        """Transform local AABB boxes into world AABBs and register them."""
        add_col = getattr(world.collision, 'add_static_collider', None)
        if not callable(add_col):
            return

        if abs(rot_y) < 1e-6 and abs(scale - 1.0) < 1e-6:
            px, py, pz = pos
            for x0, y0, z0, x1, y1, z1 in boxes:
                add_col(px + x0, py + y0, pz + z0, px + x1, py + y1, pz + z1)
            return

        rad = math.radians(rot_y)
        c, s = math.cos(rad), math.sin(rad)
        px, py, pz = pos

        for x0, y0, z0, x1, y1, z1 in boxes:
            corners = (
                (x0, y0, z0), (x1, y0, z0), (x0, y1, z0), (x1, y1, z0),
                (x0, y0, z1), (x1, y0, z1), (x0, y1, z1), (x1, y1, z1),
            )
            wx: list[float] = []
            wy: list[float] = []
            wz: list[float] = []
            for cx, cy, cz in corners:
                lx, ly, lz = cx * scale, cy * scale, cz * scale
                rx = lx * c + lz * s
                rz = -lx * s + lz * c
                wx.append(px + rx)
                wy.append(py + ly)
                wz.append(pz + rz)
            add_col(min(wx), min(wy), min(wz), max(wx), max(wy), max(wz))
