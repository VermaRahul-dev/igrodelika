from __future__ import annotations

import math
from typing import TYPE_CHECKING, Any

from game_kit.go.builder import GameObjectBuilder
import math
from .components.environment import PointLight2D
from .components.spawner_system import WaveSpawner

if TYPE_CHECKING:
    from .world import World

def deep_merge_spec(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """Recursively merge `override` on top of `base` without mutating inputs."""
    result: dict[str, Any] = dict(base)
    for key, val in override.items():
        if key in result and isinstance(result[key], dict) and isinstance(val, dict):
            result[key] = deep_merge_spec(result[key], val)
        else:
            result[key] = val
    return result

class WorldBuilder:
    """Unified stateless declarative builder populating any `World` (2D, tile, or 3D)."""

    MESH_COLLIDER_TYPES: frozenset[str] = frozenset({'mountain', 'terrain', 'hill', 'slope', 'ramp'})

    @classmethod
    def build(
        cls,
        world: World,
        manifest: dict[str, Any] | None = None,
        **overrides: Any,
    ) -> Any:
        world.clear()

        raw = manifest.get('world', manifest) if isinstance(manifest, dict) else {}
        cfg: dict[str, Any] = dict(raw) if isinstance(raw, dict) else {}
        cfg.update(overrides)
        world.metadata = cfg
        world._builder_cls = cls

        cls._register_object_types(world, cfg)
        cls._apply_common_environment(world, cfg)
        cls._build_spawners(world, cfg)
        cls.build_environment(world, cfg)

        initial_objects = cfg.get('spawn') if 'spawn' in cfg else cfg.get('objects')
        cls.spawn(world, initial_objects)
        cls.post_build(world, cfg)
        return world

    @classmethod
    def _apply_common_environment(cls, world: World, cfg: dict[str, Any]) -> None:
        env = world.environment
        if 'type' in cfg:
            env.mode = str(cfg['type']).strip().lower()
        elif 'mode' in cfg:
            env.mode = str(cfg['mode']).strip().lower()

        raw_grav = cfg.get('gravity')
        if isinstance(raw_grav, (list, tuple)):
            gx = float(raw_grav[0]) if len(raw_grav) >= 1 else 0.0
            gy = float(raw_grav[1]) if len(raw_grav) >= 2 else 0.0
            gz = float(raw_grav[2]) if len(raw_grav) >= 3 else 0.0
            env.gravity = (gx, gy, gz)
        elif isinstance(raw_grav, (int, float)):
            env.gravity = (0.0, float(raw_grav), 0.0)

        raw_wind = cfg.get('wind') or cfg.get('wind_speed')
        if isinstance(raw_wind, (list, tuple)):
            wx = float(raw_wind[0]) if len(raw_wind) >= 1 else 0.0
            wy = float(raw_wind[1]) if len(raw_wind) >= 2 else 0.0
            wz = float(raw_wind[2]) if len(raw_wind) >= 3 else 0.0
            env.wind = (wx, wy, wz)

        if 'ground_y' in cfg:
            env.ground_y = float(cfg['ground_y']) if cfg['ground_y'] is not None else None
        raw_fb = cfg.get('floor_bounds')
        if isinstance(raw_fb, (list, tuple)) and len(raw_fb) >= 2:
            env.floor_bounds = (float(raw_fb[0]), float(raw_fb[1]))
        if 'lane_tolerance' in cfg:
            lt = cfg['lane_tolerance']
            env.lane_tolerance = float(lt) if lt is not None else None
            if hasattr(world.collision, 'lane_tolerance'):
                world.collision.lane_tolerance = env.lane_tolerance

        raw_amb = cfg.get('ambient_color')
        if isinstance(raw_amb, (list, tuple)) and len(raw_amb) >= 3:
            env.ambient_color = cls._parse_rgba(raw_amb)

        if 'time_of_day' in cfg:
            env.set_time(cfg['time_of_day'])
        if 'time_scale' in cfg:
            env.time_scale = float(cfg['time_scale'])
        if 'cloud_coverage' in cfg or 'weather' in cfg:
            env.set_weather(
                cfg.get('weather', cfg.get('cloud_coverage', 0.35)),
                density=float(cfg['cloud_density']) if 'cloud_density' in cfg else None,
                fog_density=float(cfg['fog_density']) if 'fog_density' in cfg else None,
            )

        if isinstance(cfg.get('models'), dict):
            env.models_catalog = dict(cfg['models'])
        if isinstance(cfg.get('lighting'), dict):
            env.lighting_config = dict(cfg['lighting'])

    @classmethod
    def _build_spawners(cls, world: World, cfg: dict[str, Any]) -> None:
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

    @classmethod
    def build_environment(cls, world: World, cfg: dict[str, Any]) -> None:
        """Build 2D parallax/lights, TileMap layers, or 3D geometry/colliders."""
        mode = world.environment.mode

        # 1. TileMaps (tile / hybrid worlds)
        if any(k in cfg for k in ('maps', 'layers', 'rows', 'cols')) and mode != '3d':
            cls._build_tile_maps(world, cfg)

        # 2. 2D Parallax & Lights
        if mode != '3d':
            cls._build_2d_environment(world, cfg)
            return

        # 3. 3D Lights, Static Colliders & Geometry
        cls._build_3d_environment(world, cfg)

    @classmethod
    def _build_tile_maps(cls, world: World, cfg: dict[str, Any]) -> None:
        maps_bucket = cfg.get('maps')
        if isinstance(maps_bucket, dict) and maps_bucket:
            first_map_id: str | None = None
            collected_objects: list[Any] = list(cfg.get('objects') or [])

            for m_key, m_cfg in maps_bucket.items():
                if not isinstance(m_cfg, dict):
                    continue
                mid = str(m_key)
                if first_map_id is None:
                    first_map_id = mid
                cls.build_single_map(world, mid, m_cfg)

                for obj in m_cfg.get('objects') or ():
                    if isinstance(obj, dict):
                        obj_copy = dict(obj)
                        obj_copy.setdefault('map', mid)
                        collected_objects.append(obj_copy)

            if collected_objects:
                cfg['objects'] = collected_objects

            target_active = str(cfg.get('active_map') or first_map_id or 'default')
            if target_active in world.maps:
                world.active_map_name = target_active
            return

        map_id = str(cfg.get('id') or cfg.get('name') or 'default')
        cls.build_single_map(world, map_id, cfg)
        world.active_map_name = map_id

    @classmethod
    def build_single_map(cls, world: World, map_id: str, cfg: dict[str, Any]) -> Any:
        from game_kit.worlds.tile.map.tile_map import TileMap

        rows = int(cfg.get('rows', 10))
        cols = int(cfg.get('cols', 10))
        tmap = TileMap(
            rows=rows,
            cols=cols,
            fog_enabled=bool(cfg.get('fog_enabled', False)),
            hazards_enabled=bool(cfg.get('hazards_enabled', False)),
            default_move_cost=cfg.get('default_move_cost', 1.0),
        )
        world.maps[map_id] = tmap

        tilesets_map = cfg.get('tilesets')
        if isinstance(tilesets_map, dict):
            tmap.tilesets = dict(tilesets_map)

        default_ts_name = cfg.get('default_tileset')
        if default_ts_name is None and len(tmap.tilesets) == 1:
            default_ts_name = next(iter(tmap.tilesets.keys()))

        layers_cfg = cfg.get('layers')
        if isinstance(layers_cfg, dict):
            for layer_name, lcfg in layers_cfg.items():
                if not isinstance(lcfg, dict):
                    continue
                lname = str(layer_name)
                tmap.add_visual_layer(
                    lname,
                    z_index=int(lcfg.get('z_index', 0)),
                    default=lcfg.get('default', 0),
                    visible=bool(lcfg.get('visible', True)),
                    shader=lcfg.get('shader'),
                    blocks_move=bool(lcfg.get('blocks_move', False)),
                    blocks_vision=bool(lcfg.get('blocks_vision', False)),
                    move_costs=lcfg.get('move_costs'),
                    domain=str(lcfg.get('domain', 'ground')),
                )

                grid = lcfg.get('grid') if 'grid' in lcfg else lcfg.get('data')
                if isinstance(grid, list):
                    for r, row_vals in enumerate(grid):
                        if r >= rows or not isinstance(row_vals, (list, tuple)):
                            continue
                        for c, val in enumerate(row_vals):
                            if c >= cols:
                                continue
                            tmap.set_tile(lname, r, c, val)

        if default_ts_name is not None and str(default_ts_name) in tmap.tilesets:
            tmap.set_tileset(str(default_ts_name))

        if isinstance(layers_cfg, dict):
            for layer_name, lcfg in layers_cfg.items():
                if not isinstance(lcfg, dict):
                    continue
                ts_ref = lcfg.get('tileset')
                if ts_ref is not None and str(ts_ref) in tmap.tilesets:
                    ts_spec = tmap.tilesets[str(ts_ref)]
                    layer_tiles = ts_spec.get('layers', {}).get(str(layer_name))
                    if isinstance(layer_tiles, dict):
                        tmap.set_layer_tileset(
                            str(layer_name),
                            {int(tid): val for tid, val in layer_tiles.items()},
                        )

        return tmap

    @classmethod
    def _build_2d_environment(cls, world: World, cfg: dict[str, Any]) -> None:
        from graphic_kit.g2d.renderers.scene2d_renderer import ParallaxLayer2D

        for idx, layer_spec in enumerate(cfg.get('parallax') or ()):
            if not isinstance(layer_spec, dict):
                continue
            world.environment.parallax_layers.append(
                ParallaxLayer2D(
                    layer_id=str(layer_spec.get('id') or f'layer_{idx}'),
                    visual=layer_spec.get('visual') or layer_spec.get('texture') or layer_spec.get('color'),
                    z_layer=int(layer_spec.get('z_layer', -10)),
                    parallax_x=float(layer_spec.get('parallax_x', layer_spec.get('parallax', 1.0))),
                    parallax_y=float(layer_spec.get('parallax_y', layer_spec.get('parallax', 1.0))),
                    scroll_speed_x=float(layer_spec.get('scroll_speed_x', 0.0)),
                    scroll_speed_y=float(layer_spec.get('scroll_speed_y', 0.0)),
                    width=float(layer_spec['width']) if 'width' in layer_spec else None,
                    height=float(layer_spec['height']) if 'height' in layer_spec else None,
                    y=float(layer_spec.get('y', layer_spec.get('offset_y', 0.0))),
                    repeat_x=bool(layer_spec.get('repeat_x', True)),
                    repeat_y=bool(layer_spec.get('repeat_y', False)),
                    tint=cls._parse_rgba(layer_spec.get('tint')),
                    shader=layer_spec.get('shader'),
                    visible=bool(layer_spec.get('visible', True)),
                )
            )

        for box_spec in cfg.get('colliders') or cfg.get('walls') or ():
            add_static = getattr(world.collision, 'add_static_collider', None)
            if not callable(add_static):
                continue
            if isinstance(box_spec, (list, tuple)) and len(box_spec) >= 4:
                add_static(float(box_spec[0]), float(box_spec[1]), float(box_spec[2]), float(box_spec[3]))
            elif isinstance(box_spec, dict):
                x, y = float(box_spec.get('x', 0.0)), float(box_spec.get('y', 0.0))
                w, h = float(box_spec.get('width', 32.0)), float(box_spec.get('height', 32.0))
                add_static(x, y, x + w, y + h)

        for idx, l_spec in enumerate(cfg.get('lights') or ()):
            if isinstance(l_spec, dict) and 'x' in l_spec and 'y' in l_spec:
                world.environment.lights.append(
                    PointLight2D(
                        light_id=str(l_spec.get('id') or f'light2d_{idx}'),
                        x=float(l_spec['x']),
                        y=float(l_spec['y']),
                        radius=float(l_spec.get('radius', 200.0)),
                        color=cls._parse_rgba(l_spec.get('color', (1.0, 0.85, 0.55, 1.0))),
                        intensity=float(l_spec.get('intensity', 1.0)),
                    )
                )
    
    @classmethod
    def _build_3d_environment(cls, world: Any, cfg: dict[str, Any]) -> None:
        from asset_kit.manager.asset_manager import AssetManager
        from graphic_kit.g3d.factories import ModelFactory
        from math_kit import Transform

        mgr = AssetManager.default()
        env = world.environment

        if 'ground_y' in cfg:
            env.ground_y = float(cfg['ground_y']) if cfg['ground_y'] is not None else None
        if 'gravity' in cfg:
            g = cfg['gravity']
            if isinstance(g, (list, tuple)) and len(g) >= 3:
                env.gravity = (float(g[0]), float(g[1]), float(g[2]))
            elif isinstance(g, (int, float)):
                env.gravity = (0.0, float(g), 0.0)

        # --- Sky Dome & 24h Cycle ---
        sky_keys = ('sky_radius', 'time_of_day', 'weather', 'cloud_coverage', 'cloud_density', 'moon_phase')
        if any(k in cfg for k in sky_keys):
            from game_kit.world.components.sky_cycle import SkyCycle, TIME_PRESETS

            raw_tod = cfg.get('time_of_day', 'day')
            init_hours = (
                TIME_PRESETS.get(raw_tod.strip().lower(), 13.0)
                if isinstance(raw_tod, str)
                else float(raw_tod)
            )
            raw_wind = cfg.get('wind_speed') or cfg.get('wind') or (0.012, 0.006)
            wind_2d = (float(raw_wind[0]), float(raw_wind[-1]))

            cycle = SkyCycle(
                init_hours,
                time_scale=float(cfg.get('time_scale', 0.0)),
                transition_speed=float(cfg.get('transition_speed', 4.0)),
                moon_phase=float(cfg.get('moon_phase', 0.35)),
                moon_offset_deg=float(cfg.get('moon_offset_deg', 155.0)),
                moon_inclination_deg=float(cfg.get('moon_inclination_deg', 14.0)),
                moon_color=cfg.get('moon_color', 'blue'),
                moon_horizon_tint=bool(cfg.get('moon_horizon_tint', True)),
                stars_intensity=float(cfg.get('stars_intensity', 1.0)),
                cloud_coverage=float(cfg.get('cloud_coverage', 0.30)),
                cloud_density=float(cfg.get('cloud_density', 0.55)),
                wind_speed=wind_2d,
            )
            if 'weather' in cfg:
                cycle.set_weather(cfg['weather'], smooth=False)

            sky_shader_asset = mgr.load_shader(str(cfg.get('sky_shader', 'sky3d')))
            sky_model, _ = ModelFactory.build_geometry(
                {
                    'type': 'sky_dome',
                    'radius': float(cfg.get('sky_radius', 85.0)),
                    'below_horizon': float(cfg.get('below_horizon', 0.35)),
                },
                shader=sky_shader_asset,
                color=cycle.zenith_color,
            )
            env.attach_sky(
                cycle,
                sky_model,
                follow_camera=bool(cfg.get('sky_follow_camera', True)),
            )

        # --- Point Lights ---
        raw_lights = cfg.get('lights')
        if isinstance(raw_lights, list):
            for l_cfg in raw_lights:
                if isinstance(l_cfg, dict):
                    env.lights.append(dict(l_cfg))

        # --- Static Colliders ---
        raw_cols = cfg.get('colliders')
        if isinstance(raw_cols, list) and hasattr(world.collision, 'add_static_collider'):
            for c_cfg in raw_cols:
                if not isinstance(c_cfg, dict):
                    continue
                if 'min' in c_cfg and 'max' in c_cfg:
                    mn, mx = c_cfg['min'], c_cfg['max']
                    world.collision.add_static_collider(mn[0], mn[1], mn[2], mx[0], mx[1], mx[2])
                elif 'position' in c_cfg and 'size' in c_cfg:
                    pos, sz = c_cfg['position'], c_cfg['size']
                    hx, hy, hz = float(sz[0]) * 0.5, float(sz[1]) * 0.5, float(sz[2]) * 0.5
                    world.collision.add_static_collider(
                        float(pos[0]) - hx, float(pos[1]) - hy, float(pos[2]) - hz,
                        float(pos[0]) + hx, float(pos[1]) + hy, float(pos[2]) + hz,
                    )
        # --- Procedural & Static Scene Geometry ---
        raw_geom = cfg.get('geometry')
        if isinstance(raw_geom, list):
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

                raw_col = item.get('color')
                color = (
                    (
                        float(raw_col[0]),
                        float(raw_col[1]),
                        float(raw_col[2]),
                        float(raw_col[3]) if len(raw_col) >= 4 else 1.0,
                    )
                    if isinstance(raw_col, (list, tuple)) and len(raw_col) >= 3
                    else (1.0, 1.0, 1.0, 1.0)
                )

                pos = tuple(float(v) for v in item.get('position', (0.0, 0.0, 0.0))[:3])
                rot_y = float(item.get('rot_y', item.get('angle', 0.0)))
                scale = float(item.get('scale', 1.0))

                sampler = None
                conform_mode = str(item.get('conform', '')).strip().lower()
                if conform_mode in ('surface', 'top'):
                    from game_kit.worlds.world3d.samplers.surface_sampler import SurfaceSampler3D

                    px0, py0, pz0 = pos
                    max_slope = float(item.get('max_slope', 48.0))

                    def _sample(xs, zs, _px=px0, _py=py0, _pz=pz0, _m=conform_mode, _s=max_slope):
                        ys_w, valid = SurfaceSampler3D.sample_heights(
                            world, xs + _px, zs + _pz, mode=_m, max_slope_deg=_s
                        )
                        return ys_w - _py, valid

                    sampler = _sample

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
                    if bool(item.get('solid', True)) and hasattr(world.collision, 'add_static_mesh_collider'):
                        col_mode = str(item.get('collider', 'aabb')).lower()
                        tf = Transform(x=pos[0], y=pos[1], z=pos[2], ry=rot_y, sx=scale, sy=scale, sz=scale)
                        if col_mode == 'mesh':
                            world.collision.add_static_mesh_collider(model, tf)
                        elif auto_cols and hasattr(world.collision, 'add_static_collider'):
                            for box in auto_cols:
                                world.collision.add_static_collider(*box)
                        elif getattr(model, 'bounding', None) is not None and hasattr(world.collision, 'add_static_collider'):
                            b = model.bounding
                            world.collision.add_static_collider(
                                pos[0] + b[0] * scale, pos[1] + b[1] * scale, pos[2] + b[2] * scale,
                                pos[0] + b[3] * scale, pos[1] + b[4] * scale, pos[2] + b[5] * scale,
                            )






    @classmethod
    def reset_layers_and_entities(
        cls,
        world: World,
        manifest: dict[str, Any],
        *,
        clear_layers: tuple[str, ...] = ('board', 'icons'),
    ) -> None:
        raw = manifest.get('world', manifest) if isinstance(manifest, dict) else {}
        cfg: dict[str, Any] = dict(raw) if isinstance(raw, dict) else {}

        world.clear(maps=False, entities=True)
        tmap = world.active_map
        layers_cfg = cfg.get('layers')
        if tmap is not None and isinstance(layers_cfg, dict):
            for layer_name in clear_layers:
                grid = layers_cfg.get(layer_name, {}).get('grid')
                if grid is not None and layer_name in tmap.visual_layers:
                    tmap.visual_layers[layer_name].data[:] = grid
                    tmap.clear_layer(layer_name)

        cls._build_spawners(world, cfg)
        initial_objects = cfg.get('spawn') if 'spawn' in cfg else cfg.get('objects')
        cls.spawn(world, initial_objects)

    @classmethod
    def _register_object_types(cls, world: World, cfg: dict[str, Any]) -> None:
        world.object_types.clear()
        raw_single = cfg.get('object_type')
        if isinstance(raw_single, dict):
            t_name = str(raw_single.get('name') or raw_single.get('kind') or '').strip()
            if t_name:
                spec = dict(raw_single)
                spec.setdefault('kind', t_name)
                spec.pop('id', None)
                spec.pop('entity_id', None)
                world.object_types[t_name] = spec

        raw_multi = cfg.get('object_types')
        if isinstance(raw_multi, dict):
            for t_name, t_spec in raw_multi.items():
                if isinstance(t_spec, dict):
                    clean_name = str(t_name).strip()
                    spec = dict(t_spec)
                    spec.setdefault('kind', clean_name)
                    spec.pop('id', None)
                    spec.pop('entity_id', None)
                    world.object_types[clean_name] = spec

    @classmethod
    def get_object_type(cls, world: World, type_name: str) -> dict[str, Any] | None:
        key = str(type_name).strip()
        if not key:
            return None
        if key in world.object_types:
            return world.object_types[key]

        from asset_kit.manager.asset_manager import AssetManager

        cached = AssetManager.default().cache.get('object_types', key)
        return cached.value if (cached is not None and isinstance(cached.value, dict)) else None

    @classmethod
    def resolve_entity_spec(cls, world: World, spec: dict[str, Any]) -> dict[str, Any]:
        type_key = str(spec.get('type') or '').strip()
        if not type_key:
            return dict(spec)
        base_spec = cls.get_object_type(world, type_key)
        if isinstance(base_spec, dict):
            merged = deep_merge_spec(base_spec, spec)
            merged.pop('type', None)
            return merged
        cleaned = dict(spec)
        cleaned.pop('type', None)
        return cleaned

    @classmethod
    def spawn_entity(cls, world: World, type_name: str, **overrides: Any) -> Any:
        resolved = cls.resolve_entity_spec(world, {'type': type_name, **overrides})
        entity = cls.create_entity(world, resolved, len(world.entities))
        if entity is not None:
            world.add_entity(entity)
        return entity

    @classmethod
    def create_entity(cls, world: World, spec: dict[str, Any], index: int = 0) -> Any:
        cfg = dict(spec)
        if 'id' not in cfg and 'entity_id' not in cfg:
            base = str(cfg.get('kind') or cfg.get('entity_type') or 'entity')
            cfg['id'] = f'{base}_{index}'
        if 'row' in cfg or 'col' in cfg:
            tmap = world.active_map
            if tmap is not None:
                cfg.setdefault('tile_size', getattr(tmap, 'tile_size', 1.0))
        return GameObjectBuilder.build(cfg)

    @classmethod
    def post_build(cls, world: World, cfg: dict[str, Any]) -> None:
        cam_cfg = cfg.get('camera')
        if not isinstance(cam_cfg, dict):
            return
        if world.environment.mode == '3d':
            from game_kit.worlds.world3d.camera3d import Camera3D

            cam = Camera3D(mode=str(cam_cfg.get('mode', 'free')))
            pos = cam_cfg.get('position') or cam_cfg.get('pos') or (0.0, 1.6, 4.0)
            cam.position = (float(pos[0]), float(pos[1]), float(pos[2]))
            cam.yaw = float(cam_cfg.get('yaw', 0.0))
            cam.pitch = float(cam_cfg.get('pitch', 0.0))
            if 'distance' in cam_cfg:
                cam.distance = float(cam_cfg['distance'])
            if 'shoulder_offset' in cam_cfg:
                cam.shoulder_offset = float(cam_cfg['shoulder_offset'])
            target_ref = cam_cfg.get('target')
            if isinstance(target_ref, str):
                target_ent = world.entities.get(target_ref)
                if target_ent is not None:
                    cam.attach(target_ent, mode=cam_cfg.get('mode'), align_yaw=True)
            world.active_camera = cam
        else:
            from game_kit.worlds.world2d.camera2d import Camera2D

            cam_kwargs = dict(cam_cfg)
            target_id = cam_kwargs.pop('target', None)
            sec_id = cam_kwargs.pop('secondary_target', None)
            cam = Camera2D(**cam_kwargs)
            if isinstance(target_id, str):
                target_ent = world.entities.get(target_id)
                if target_ent is not None:
                    cam.attach(target_ent, snap=True)
            if isinstance(sec_id, str):
                cam.secondary_target = world.entities.get(sec_id)
            world.active_camera = cam

    @classmethod
    def spawn(cls, world: World, objects_spec: list[dict[str, Any]] | None = None) -> None:
        if objects_spec:
            for idx, spec in enumerate(objects_spec):
                if not isinstance(spec, dict):
                    continue
                resolved = cls.resolve_entity_spec(world, spec)
                entity = cls.create_entity(world, resolved, idx)
                if entity is not None:
                    world.add_entity(entity)
        else:
            world.spawn_default()
        world.on_spawned()

    @staticmethod
    def _parse_rgba(raw_col: Any) -> tuple[float, float, float, float]:
        if isinstance(raw_col, (list, tuple)) and len(raw_col) >= 3:
            return (
                float(raw_col[0]),
                float(raw_col[1]),
                float(raw_col[2]),
                float(raw_col[3]) if len(raw_col) >= 4 else 1.0,
            )
        return (1.0, 1.0, 1.0, 1.0)

    @staticmethod
    def _parse_vec3(raw: Any) -> tuple[float, float, float]:
        if isinstance(raw, (list, tuple)):
            return (
                float(raw[0]) if len(raw) >= 1 else 0.0,
                float(raw[1]) if len(raw) >= 2 else 0.0,
                float(raw[2]) if len(raw) >= 3 else 0.0,
            )
        return (0.0, 0.0, 0.0)

    @staticmethod
    def _parse_scale(raw_scale: Any) -> tuple[float, float, float]:
        if isinstance(raw_scale, (int, float)):
            s = float(raw_scale)
            return (s, s, s)
        if isinstance(raw_scale, (list, tuple)) and len(raw_scale) >= 3:
            return (float(raw_scale[0]), float(raw_scale[1]), float(raw_scale[2]))
        return (1.0, 1.0, 1.0)

__all__ = [
    'deep_merge_spec',
    'WorldBuilder',
]
