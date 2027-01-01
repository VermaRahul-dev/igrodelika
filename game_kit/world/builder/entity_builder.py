from __future__ import annotations

from typing import TYPE_CHECKING, Any

from game_kit.go.builder import GameObjectBuilder
from .utils import deep_merge_spec

if TYPE_CHECKING:
    from ..world import World


class EntityBuilder:
    """Registers object type prefabs, resolves entity specs, and spawns GameObjects into World."""

    @classmethod
    def build(cls, world: World, cfg: dict[str, Any]) -> None:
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
    def spawn_entity(cls, world: World, type_name: str, **overrides: Any) -> Any:
        resolved = cls.resolve_entity_spec(world, {'type': type_name, **overrides})
        entity = cls.create_entity(world, resolved, len(world.entities))
        if entity is not None:
            world.add_entity(entity)
        return entity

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
