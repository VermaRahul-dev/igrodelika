from __future__ import annotations

from collections.abc import Callable
from typing import Any

import numpy as np

from graphic_kit.g3d.m3d.animation3d import compute_model_profile_boxes
from math_kit import Collider2D, Collider3D, RigidBody, Transform
from math_kit.geometry2d import polygon_from_alpha_mask

from .components.appearance2d import Appearance2D
from .components.appearance3d import Appearance3D
from .components.audio_emitter import AudioEmitter, SoundCue
from .components.facing import FacingController
from .components.grid_body import GridBody
from .components.grid_navigator import GridNavigator
from .components.info import ObjectInfo
from .components.physics_body import PhysicsBody
from .components.trigger_zone import TriggerZone
from .components.visual_slots import VisualSlots
from .game_object import GameObject


class GameObjectBuilder:
    """Unified declarative builder constructing `GameObject` instances for 2D, tile, and 3D worlds."""

    _CUSTOM_BUILDERS: dict[str, Callable[..., GameObject]] = {}
    _TEXTURE_COLLIDER_CACHE: dict[tuple[Any, ...], Collider2D | None] = {}

    @classmethod
    def register(cls, entity_type: str, builder_fn: Callable[..., GameObject]) -> None:
        cls._CUSTOM_BUILDERS[str(entity_type).strip().lower()] = builder_fn

    @classmethod
    def clear_cache(cls) -> None:
        cls._TEXTURE_COLLIDER_CACHE.clear()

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
        is_grid = any(k in cfg for k in ('row', 'col', 'tile_size', 'footprint', 'blocks_cell', 'pushable'))

        info = cls._build_info(cfg)
        transform = cls._build_transform(cfg, is_3d=is_3d)
        visual2d = cls._build_visual2d(cfg) if (not is_3d or 'visuals' in cfg or 'assets' in cfg) else None
        visual3d = cls._build_visual3d(cfg) if is_3d else None
        physics = cls._build_physics(cfg, is_3d=is_3d, visual2d=visual2d)
        grid = cls._build_grid(cfg) if is_grid else None
        navigator = cls._build_navigator(cfg, grid=grid)
        facing = cls._build_facing(cfg)
        audio = cls._build_audio(cfg)
        ai = cls._build_ai(cfg)
        trigger = cls._build_trigger(cfg)
        camera = cls._build_camera(cfg, is_3d=is_3d)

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

        if grid is not None and ('row' in cfg or 'col' in cfg):
            grid.teleport(float(cfg.get('row', 0.0)), float(cfg.get('col', 0.0)))
            if obj.transform_start is not None:
                obj.transform_start.set_pos(*obj.transform.position)
            if obj.facing is not None:
                obj.facing.on_attach(obj)

        fit_h = cfg.get('fit_height')
        if fit_h is not None and obj.visual3d is not None:
            obj.visual3d.fit_height(float(fit_h), obj.transform)
            if obj.transform_start is not None:
                obj.transform_start.set_scale(*obj.transform.scale)

        if obj.physics is not None and obj.physics.collider is None and bool(cfg.get('auto_collider', True)):
            cls._apply_auto_collider(obj, cfg.get('collider'))

        raw_props = cfg.get('props')
        if isinstance(raw_props, dict) and raw_props:
            obj.props = raw_props

        return obj


    @staticmethod
    def _build_info(cfg: dict[str, Any]) -> ObjectInfo:
        team = cfg.get('team')
        team_id = int(cfg.get('team_id', 1 if team == 'enemy' else 0))
        raw_id = cfg.get('entity_id') or cfg.get('id')
        kwargs: dict[str, Any] = {
            'name': str(cfg.get('name') or raw_id or ''),
            'kind': str(cfg.get('kind') or cfg.get('type') or 'entity'),
            'entity_type': str(cfg.get('entity_type') or 'unit'),
            'team': team,
            'team_id': team_id,
            'tags': set(cfg.get('tags') or ()),
            'immune_tags': set(cfg.get('immune_tags') or ()),
            'z_layer': cfg.get('z_layer'),
            'selectable': cfg.get('selectable'),
            'group_selectable': cfg.get('group_selectable'),
        }
        if raw_id is not None:
            kwargs['entity_id'] = str(raw_id)
        return ObjectInfo(**kwargs)

    @staticmethod
    def _build_transform(cfg: dict[str, Any], *, is_3d: bool) -> Transform:
        raw_pos = cfg.get('position') or cfg.get('pos')
        if isinstance(raw_pos, (list, tuple)) and len(raw_pos) >= 2:
            x, y = float(raw_pos[0]), float(raw_pos[1])
            z = float(raw_pos[2]) if len(raw_pos) >= 3 else 0.0
        else:
            x = float(cfg.get('x', 0.0))
            y = float(cfg.get('y', 0.0))
            z = float(cfg.get('z', 0.0))

        rx = float(cfg.get('rx', 0.0))
        ry = float(cfg.get('ry', cfg.get('angle', 0.0) if is_3d else 0.0))
        rz = float(cfg.get('rz', 0.0 if is_3d else cfg.get('angle', 0.0)))

        raw_scale = cfg.get('scale')
        if isinstance(raw_scale, (list, tuple)) and len(raw_scale) >= 2:
            sx, sy = float(raw_scale[0]), float(raw_scale[1])
            sz = float(raw_scale[2]) if len(raw_scale) >= 3 else 1.0
        elif isinstance(raw_scale, (int, float)):
            sx = sy = sz = float(raw_scale)
        else:
            sx = float(cfg.get('scale_x', 1.0))
            sy = float(cfg.get('scale_y', 1.0))
            sz = float(cfg.get('scale_z', 1.0))

        return Transform(x=x, y=y, z=z, rx=rx, ry=ry, rz=rz, sx=sx, sy=sy, sz=sz)

    @classmethod
    def _build_visual2d(cls, cfg: dict[str, Any]) -> Appearance2D | None:
        raw_visuals = cfg.get('visuals') or cfg.get('assets')
        if raw_visuals is None and 'current_visual' not in cfg and 'width' not in cfg and 'size' not in cfg:
            return None

        raw_state = cfg.get('initial_state') or cfg.get('state')
        if raw_state:
            initial_state = str(raw_state).strip().lower()
        elif isinstance(raw_visuals, dict) and raw_visuals:
            initial_state = 'default' if 'default' in raw_visuals else str(next(iter(raw_visuals.keys()))).strip().lower()
        else:
            initial_state = 'default'

        if isinstance(raw_visuals, str):
            visuals: dict[str, Any] = {'default': raw_visuals}
            if initial_state != 'default':
                visuals[initial_state] = raw_visuals
        elif isinstance(raw_visuals, (list, tuple)):
            visuals = {'default': tuple(raw_visuals)}
            if initial_state != 'default':
                visuals[initial_state] = tuple(raw_visuals)
        elif isinstance(raw_visuals, dict):
            visuals = dict(raw_visuals)
        else:
            visuals = {}

        raw_size = cfg.get('size')
        if isinstance(raw_size, (list, tuple)) and len(raw_size) >= 2:
            w, h = float(raw_size[0]), float(raw_size[1])
        else:
            w = float(cfg.get('width', 32.0))
            h = float(cfg.get('height', 32.0))

        raw_slots = cfg.get('slots')
        slots = VisualSlots(raw_slots) if isinstance(raw_slots, dict) and raw_slots else None

        return Appearance2D(
            visuals=visuals,
            overlay_layers=cfg.get('overlay_layers'),
            slots=slots,
            width=w,
            height=h,
            anchor=str(cfg.get('anchor', 'bottom_center')),
            has_shadow=bool(cfg.get('has_shadow', False)),
            current_visual=cfg.get('current_visual'),
            flip_x=bool(cfg.get('flip_x', False)),
            flip_y=bool(cfg.get('flip_y', False)),
            state=initial_state,
            tint_color=cls._parse_tint(cfg),
            visible=bool(cfg.get('visible', True)),
            playing=bool(cfg.get('playing', True)),
        )

    @classmethod
    def _build_visual3d(cls, cfg: dict[str, Any]) -> Appearance3D:
        model_obj = cfg.get('model')
        if isinstance(model_obj, str) and model_obj.strip():
            from asset_kit.manager.asset_manager import AssetManager

            mgr = AssetManager.default()
            name = model_obj.strip()
            try:
                model_obj = mgr.load_model_bundle(name)
            except FileNotFoundError:
                model_obj = mgr.load_model(name)

        raw_off = cfg.get('model_offset', (0.0, 0.0, 0.0))
        model_offset = (
            float(raw_off[0]),
            float(raw_off[1]),
            float(raw_off[2]) if len(raw_off) >= 3 else 0.0,
        )
        initial_state = str(cfg.get('initial_state') or cfg.get('state') or 'idle').lower()

        return Appearance3D(
            model=model_obj,
            gpu_skinning=bool(cfg.get('gpu_skinning', True)),
            model_offset=model_offset,
            anim_speed=float(cfg.get('anim_speed', 1.0)),
            loop_anim=bool(cfg['loop_anim']) if 'loop_anim' in cfg else None,
            cast_shadow=bool(cfg.get('cast_shadow', True)),
            receive_shadow=bool(cfg.get('receive_shadow', True)),
            state=initial_state,
            tint_color=cls._parse_tint(cfg),
            visible=bool(cfg.get('visible', True)),
            playing=bool(cfg.get('playing', True)),
        )

    @classmethod
    def _build_physics(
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
            collider = cls._build_explicit_collider(col_spec, is_3d=is_3d)

        if isinstance(states_spec, dict):
            for st_name, st_cfg in states_spec.items():
                st_col = cls._build_explicit_collider(st_cfg, is_3d=is_3d)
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
    def _build_explicit_collider(cls, spec: Any, *, is_3d: bool) -> Collider2D | Collider3D | None:
        if not isinstance(spec, dict):
            return None
        shape = str(spec.get('shape') or spec.get('type') or ('aabb' if is_3d else 'rect')).strip().lower()
        is_trig = bool(spec.get('is_trigger', False))
        raw_off = spec.get('offset', (0.0, 0.0, 0.0))

        if is_3d:
            off3 = (float(raw_off[0]), float(raw_off[1]), float(raw_off[2]) if len(raw_off) >= 3 else 0.0)
            if shape in ('complex', 'compound') and isinstance(spec.get('parts'), list):
                parts = [p for p in (cls._build_explicit_collider(i, is_3d=True) for i in spec['parts']) if isinstance(p, Collider3D)]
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
    def _apply_auto_collider(cls, obj: GameObject, col_spec: Any) -> None:
        if obj.physics is None:
            return
        if obj.visual3d is not None and obj.visual3d.render_model is not None:
            m = obj.visual3d.render_model
            is_char = bool(obj.visual3d.animator is not None or obj.info.entity_type == 'unit')
            mode = str(col_spec.get('shape', 'complex') if isinstance(col_spec, dict) else (col_spec or ('complex' if is_char else 'aabb'))).lower()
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
                    verts = polygon_from_alpha_mask(mask, width=visual2d.width, height=visual2d.height, anchor=visual2d.anchor, max_vertices=max_verts, flip_y=True)
                    cls._TEXTURE_COLLIDER_CACHE[cache_key] = Collider2D.polygon(verts, is_trigger=is_trig) if verts is not None else None
                else:
                    cls._TEXTURE_COLLIDER_CACHE[cache_key] = None
            col = cls._TEXTURE_COLLIDER_CACHE[cache_key]
            if col is not None:
                out[state_name] = col
        return out

    @staticmethod
    def _build_grid(cfg: dict[str, Any]) -> GridBody:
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

    @staticmethod
    def _build_navigator(cfg: dict[str, Any], *, grid: GridBody | None) -> GridNavigator | None:
        nav_keys = ('navigable', 'use_terrain_cost', 'path_algo', 'auto_replan', 'pass_through_allies')
        if not (cfg.get('navigable', False) or any(k in cfg for k in nav_keys[1:])):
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
    def _build_facing(cfg: dict[str, Any]) -> FacingController | None:
        mode = cfg.get('facing_mode')
        if mode and str(mode).strip().lower() != 'none':
            offset = cfg.get('facing_offset', cfg.get('angle_offset', 0.0))
            return FacingController(mode=str(mode).strip().lower(), angle_offset=float(offset))
        return None

    @staticmethod
    def _build_audio(cfg: dict[str, Any]) -> AudioEmitter | None:
        raw_audio = cfg.get('audio') or cfg.get('sounds')
        if not raw_audio:
            return None
        if isinstance(raw_audio, str):
            return AudioEmitter(on_spawn=SoundCue.from_spec(raw_audio))
        if isinstance(raw_audio, dict):
            if any(k in raw_audio for k in ('on_spawn', 'on_destroy', 'states')):
                return AudioEmitter(
                    on_spawn=raw_audio.get('on_spawn'),
                    on_destroy=raw_audio.get('on_destroy'),
                    states=raw_audio.get('states') or {},
                    spatial=bool(raw_audio.get('spatial', True)),
                )
            on_spawn = raw_audio.get('spawn') or raw_audio.get('default')
            on_destroy = raw_audio.get('destroy')
            states = {k: v for k, v in raw_audio.items() if k not in ('spawn', 'default', 'destroy')}
            return AudioEmitter(on_spawn=on_spawn, on_destroy=on_destroy, states=states)
        return None

    @staticmethod
    def _build_trigger(cfg: dict[str, Any]) -> TriggerZone | None:
        trig_cfg = cfg.get('trigger')
        mods = cfg.get('modifiers')
        if not isinstance(trig_cfg, dict) and not isinstance(mods, dict):
            return None
        t = trig_cfg if isinstance(trig_cfg, dict) else {}
        return TriggerZone(
            radius=float(t.get('radius', cfg.get('radius', 2.0))),
            modifiers=dict(t.get('modifiers') or mods or {}),
            affect_teams=set(t['affect_teams']) if 'affect_teams' in t else None,
            ignore_tags=set(t.get('ignore_tags') or ()),
            active=bool(t.get('active', True)),
        )

    @staticmethod
    def _build_camera(cfg: dict[str, Any], *, is_3d: bool) -> Any:
        cam_cfg = cfg.get('camera')
        if not isinstance(cam_cfg, dict):
            return None
        if is_3d:
            from game_kit.worlds.world3d.camera3d import Camera3D

            return Camera3D(**cam_cfg)
        from game_kit.worlds.world2d.camera2d import Camera2D

        return Camera2D(**cam_cfg)

    @staticmethod
    def _parse_tint(cfg: dict[str, Any]) -> tuple[float, float, float, float]:
        raw = cfg.get('tint_color') or cfg.get('tint')
        if isinstance(raw, (list, tuple)) and len(raw) >= 4:
            return (float(raw[0]), float(raw[1]), float(raw[2]), float(raw[3]))
        return (1.0, 1.0, 1.0, 1.0)


    @staticmethod
    def _build_ai(cfg: dict[str, Any]) -> Any:
        raw_ai = cfg.get('ai')
        if not raw_ai:
            return None
        from asset_kit.manager.asset_manager import AssetManager
        from game_kit.ai.system import AIComponent

        mgr = AssetManager.default()
        names = [raw_ai] if isinstance(raw_ai, str) else list(raw_ai)
        blueprints = [mgr.load_ai(str(n).strip()) for n in names if isinstance(n, str) and n.strip()]
        if not blueprints:
            return None
        tick_interval = float(cfg.get('ai_tick_interval', 0.0))
        return AIComponent(blueprints=blueprints, tick_interval=tick_interval)


__all__ = [
    'GameObjectBuilder',
]
