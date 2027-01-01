from __future__ import annotations

from typing import TYPE_CHECKING, Any

from ..protocols import MapChangedEvent

if TYPE_CHECKING:
    from ..world import World


class TileBuilder:
    """Builds and resets TileMap instances, visual layers, and tilesets."""

    @classmethod
    def build(cls, world: World, cfg: dict[str, Any]) -> None:
        if world.environment.mode == '3d':
            return
        if not any(k in cfg for k in ('maps', 'layers', 'rows', 'cols')):
            return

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
                world.emit_event(MapChangedEvent(map_name=target_active))
            return

        map_id = str(cfg.get('id') or cfg.get('name') or 'default')
        cls.build_single_map(world, map_id, cfg)
        world.active_map_name = map_id
        world.emit_event(MapChangedEvent(map_name=map_id))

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
    def reset_layers(
        cls,
        world: World,
        cfg: dict[str, Any],
        clear_layers: tuple[str, ...] = ('board', 'icons'),
    ) -> None:
        tmap = world.active_map
        layers_cfg = cfg.get('layers')
        if tmap is None:
            return
        for layer_name in clear_layers:
            if layer_name not in tmap.visual_layers:
                continue
            grid = layers_cfg.get(layer_name, {}).get('grid') if isinstance(layers_cfg, dict) else None
            if grid is not None:
                tmap.visual_layers[layer_name].data[:] = grid
                tmap.visual_layers[layer_name].dirty = True
            else:
                tmap.clear_layer(layer_name)
