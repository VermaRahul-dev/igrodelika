from __future__ import annotations

from typing import TYPE_CHECKING, Any

import numpy as np
from graphic_kit.g3d.m3d.animation3d import compute_model_profile_boxes
from math_kit import Collider2D, Collider3D, RigidBody
from math_kit.geometry2d import polygon_from_alpha_mask

from ..components.appearance2d import Appearance2D
from ..components.physics_body import PhysicsBody

if TYPE_CHECKING:
    from ..game_object import GameObject


class PhysicsBuilder:
    """Builds PhysicsBody, explicit 2D/3D colliders, alpha-hull colliders, and auto-colliders."""

    _TEXTURE_COLLIDER_CACHE: dict[tuple[Any, ...], Collider2D | None] = {}

    @classmethod
    def clear_cache(cls) -> None:
        cls._TEXTURE_COLLIDER_CACHE.clear()

    @classmethod
    def build(
        cls,
        cfg: dict[str, Any],
        *,
        is_3d: bool,
        visual2d: Appearance2D | None,
    ) -> PhysicsBody | None:
        rb_cfg = cfg.get('rigid_body')
        rb = (
            RigidBody(
                mass=float(rb_cfg.get('mass', 1.0)),
                drag=float(rb_cfg.get('drag', 0.0)),
                restitution=float(rb_cfg.get('restitution', 0.0)),
            )
            if isinstance(rb_cfg, dict)
            else None
        )

        col_spec = cfg.get('collider') if 'collider' in cfg else cfg.get('bounding')
        states_spec = cfg.get('colliders_by_state')
        by_state: dict[str, Collider2D | Collider3D] = {}

        if isinstance(col_spec, dict) and str(col_spec.get('shape', '')).lower() in ('texture', 'alpha_polygon', 'hull'):
            if visual2d is not None:
                by_state = cls._build_texture_colliders(col_spec, visual2d)
            collider = next(iter(by_state.values()), None)
        else:
            collider = cls.build_explicit_collider(col_spec, is_3d=is_3d)

        if isinstance(states_spec, dict):
            for st_name, st_cfg in states_spec.items():
                st_col = cls.build_explicit_collider(st_cfg, is_3d=is_3d)
                if st_col is not None:
                    by_state[str(st_name).strip().lower()] = st_col

        if rb is None and collider is None and not by_state and not bool(cfg.get('auto_collider', True)):
            return None

        return PhysicsBody(
            rigid_body=rb,
            collider=collider,
            colliders_by_state=by_state,
            is_3d=is_3d,
        )

    @classmethod
    def build_explicit_collider(cls, spec: Any, *, is_3d: bool) -> Collider2D | Collider3D | None:
        if not isinstance(spec, dict):
            return None
        shape = str(spec.get('shape') or spec.get('type') or ('aabb' if is_3d else 'rect')).strip().lower()
        is_trig = bool(spec.get('is_trigger', False))
        raw_off = spec.get('offset', (0.0, 0.0, 0.0))

        if is_3d:
            off3 = (float(raw_off[0]), float(raw_off[1]), float(raw_off[2]) if len(raw_off) >= 3 else 0.0)
            if shape in ('complex', 'compound') and isinstance(spec.get('parts'), list):
                parts = [p for p in (cls.build_explicit_collider(i, is_3d=True) for i in spec['parts']) if isinstance(p, Collider3D)]
                return Collider3D.complex(parts, is_trigger=is_trig) if parts else None
            if shape == 'sphere':
                return Collider3D.sphere(float(spec.get('radius', 0.5)), offset=off3, is_trigger=is_trig)
            if shape in ('aabb', 'box'):
                sz = spec.get('size', (1.0, 1.0, 1.0))
                return Collider3D.aabb(size=(float(sz[0]), float(sz[1]), float(sz[2])), offset=off3, is_trigger=is_trig)
            if shape == 'mesh':
                src = spec.get('mesh') or spec.get('model')
                return Collider3D.from_mesh(src, is_trigger=is_trig) if src is not None else None
            return None

        off2 = (float(raw_off[0]), float(raw_off[1]))
        if shape == 'circle':
            return Collider2D.circle(float(spec.get('radius', 0.5)), offset=off2, is_trigger=is_trig)
        if shape in ('rect', 'box', 'aabb'):
            sz = spec.get('size') or spec.get('half_extents') or (1.0, 1.0)
            w, h = (float(sz[0]), float(sz[1])) if isinstance(sz, (list, tuple)) and len(sz) >= 2 else (float(sz), float(sz))
            return Collider2D.rect(w, h, offset=off2, is_trigger=is_trig)
        if shape == 'polygon':
            return Collider2D.polygon(spec.get('vertices') or spec.get('points') or [], offset=off2, is_trigger=is_trig)
        return None

    @classmethod
    def apply_auto_collider(cls, obj: GameObject, col_spec: Any) -> None:
        if obj.physics is None or obj.physics.collider is not None:
            return

        if obj.visual3d is not None and obj.visual3d.render_model is not None:
            m = obj.visual3d.render_model
            is_char = bool(obj.visual3d.animator is not None or obj.info.entity_type == 'unit')
            mode = str(
                col_spec.get('shape', 'complex') if isinstance(col_spec, dict) else (col_spec or ('complex' if is_char else 'aabb'))
            ).lower()
            is_trig = bool(col_spec.get('is_trigger', False)) if isinstance(col_spec, dict) else False

            if mode == 'mesh':
                obj.physics.collider = Collider3D.from_mesh(obj.visual3d.model or m, is_trigger=is_trig)
                obj.physics.default_collider = obj.physics.collider
                return

            if mode in ('complex', 'compound', 'auto'):
                boxes = compute_model_profile_boxes(obj.visual3d.model or m, clamp_arm_span=is_char)
                if boxes:
                    ox, oy, oz = obj.visual3d.model_offset
                    parts = [Collider3D.aabb(size=sz, offset=(c[0] + ox, c[1] + oy, c[2] + oz), is_trigger=is_trig) for sz, c in boxes]
                    obj.physics.collider = Collider3D.complex(parts, is_trigger=is_trig)
                    obj.physics.default_collider = obj.physics.collider
                    return

            if getattr(m, 'bounding_type', None) == 'aabb3d' and getattr(m, 'bounding', None) is not None:
                min_x, min_y, min_z, max_x, max_y, max_z = m.bounding
                sx, sy, sz = max(0.05, max_x - min_x), max(0.05, max_y - min_y), max(0.05, max_z - min_z)
                ox, oy, oz = obj.visual3d.model_offset
                ctr = (0.5 * (min_x + max_x) + ox, 0.5 * (min_y + max_y) + oy, 0.5 * (min_z + max_z) + oz)
                obj.physics.collider = (
                    Collider3D.sphere(0.5 * max(sx, sy, sz), offset=ctr, is_trigger=is_trig)
                    if mode == 'sphere'
                    else Collider3D.aabb(size=(sx, sy, sz), offset=ctr, is_trigger=is_trig)
                )
                obj.physics.default_collider = obj.physics.collider
                return

        if obj.grid is not None:
            ts = obj.grid.tile_size
            fp_r, fp_c = obj.grid.footprint
            obj.physics.collider = Collider2D.rect(ts * fp_c, ts * fp_r)
            obj.physics.default_collider = obj.physics.collider
        elif obj.visual2d is not None:
            w, h, anchor = obj.visual2d.width, obj.visual2d.height, obj.visual2d.anchor
            ox = 0.0 if anchor != 'bottom_left' else w * 0.5
            oy = h * 0.5 if anchor != 'center' else 0.0
            obj.physics.collider = Collider2D.rect(w, h, offset=(ox, oy))
            obj.physics.default_collider = obj.physics.collider

    @classmethod
    def _build_texture_colliders(cls, col_cfg: dict[str, Any], visual2d: Appearance2D) -> dict[str, Collider2D | Collider3D]:
        threshold = float(col_cfg.get('alpha_threshold', 0.2))
        max_verts = int(col_cfg.get('max_vertices', 12))
        is_trig = bool(col_cfg.get('is_trigger', False))
        out: dict[str, Collider2D | Collider3D] = {}

        for state_name, vis_spec in visual2d.visuals.items():
            key = vis_spec[0] if isinstance(vis_spec, (list, tuple)) and vis_spec else vis_spec
            if not isinstance(key, str) or key.startswith(('mdi:', '#')):
                continue
            cache_key = (key, round(visual2d.width, 3), round(visual2d.height, 3), visual2d.anchor, threshold, max_verts, is_trig)
            if cache_key not in cls._TEXTURE_COLLIDER_CACHE:
                from asset_kit.manager.asset_manager import AssetManager

                tex = AssetManager.default().load_texture(key)
                if tex is not None and hasattr(tex, 'pixels') and hasattr(tex, 'size'):
                    tw, th = int(tex.size[0]), int(tex.size[1])
                    rgba = np.frombuffer(tex.pixels, dtype=np.uint8).reshape((th, tw, 4))
                    mask = (rgba[:, :, 3].astype(np.float32) / 255.0) >= threshold
                    verts = polygon_from_alpha_mask(
                        mask,
                        width=visual2d.width,
                        height=visual2d.height,
                        anchor=visual2d.anchor,
                        max_vertices=max_verts,
                        flip_y=True,
                    )
                    cls._TEXTURE_COLLIDER_CACHE[cache_key] = Collider2D.polygon(verts, is_trigger=is_trig) if verts is not None else None
                else:
                    cls._TEXTURE_COLLIDER_CACHE[cache_key] = None
            col = cls._TEXTURE_COLLIDER_CACHE[cache_key]
            if col is not None:
                out[state_name] = col
        return out
