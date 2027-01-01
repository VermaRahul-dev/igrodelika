from __future__ import annotations

from typing import TYPE_CHECKING, Any

from ..protocols import MapChangedEvent
from .camera_builder import CameraBuilder
from .entity_builder import EntityBuilder
from .env2d_builder import Env2DBuilder
from .env3d_builder import Env3DBuilder
from .environment_builder import EnvironmentBuilder
from .input_builder import InputBuilder
from .spawner_builder import SpawnerBuilder
from .tile_builder import TileBuilder
from .utils import deep_merge_spec, parse_rgba, parse_scale, parse_vec3

if TYPE_CHECKING:
    from ..world import World


class WorldBuilder:
    """Unified stateless declarative builder populating any `World` (2D, tile, or 3D)."""

    MESH_COLLIDER_TYPES: frozenset[str] = Env3DBuilder.MESH_COLLIDER_TYPES

    @classmethod
    def build(
        cls,
        world: World,
        manifest: dict[str, Any] | None = None,
        **overrides: Any,
    ) -> World:
        world.clear()

        raw = manifest.get('world', manifest) if isinstance(manifest, dict) else {}
        cfg: dict[str, Any] = dict(raw) if isinstance(raw, dict) else {}
        cfg.update(overrides)
        world.metadata = cfg
        world._builder_cls = cls

        EntityBuilder.build(world, cfg)
        EnvironmentBuilder.build(world, cfg)
        SpawnerBuilder.build(world, cfg)
        cls.build_environment(world, cfg)

        initial_objects = cfg.get('spawn') if 'spawn' in cfg else cfg.get('objects')
        cls.spawn(world, initial_objects)
        cls.post_build(world, cfg)
        world.flush_events()
        return world

    @classmethod
    def build_environment(cls, world: World, cfg: dict[str, Any]) -> None:
        """Build 2D parallax/lights, TileMap layers, or 3D geometry/colliders."""
        if world.environment.mode == '3d':
            Env3DBuilder.build(world, cfg)
            return

        TileBuilder.build(world, cfg)
        Env2DBuilder.build(world, cfg)

    @classmethod
    def build_single_map(cls, world: World, map_id: str, cfg: dict[str, Any]) -> Any:
        return TileBuilder.build_single_map(world, map_id, cfg)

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
        TileBuilder.reset_layers(world, cfg, clear_layers=clear_layers)
        SpawnerBuilder.build(world, cfg)

        initial_objects = cfg.get('spawn') if 'spawn' in cfg else cfg.get('objects')
        cls.spawn(world, initial_objects)
        world.emit_event(MapChangedEvent(map_name=world.active_map_name))
        world.flush_events()

    @classmethod
    def get_object_type(cls, world: World, type_name: str) -> dict[str, Any] | None:
        return EntityBuilder.get_object_type(world, type_name)

    @classmethod
    def resolve_entity_spec(cls, world: World, spec: dict[str, Any]) -> dict[str, Any]:
        return EntityBuilder.resolve_entity_spec(world, spec)

    @classmethod
    def spawn_entity(cls, world: World, type_name: str, **overrides: Any) -> Any:
        return EntityBuilder.spawn_entity(world, type_name, **overrides)

    @classmethod
    def create_entity(cls, world: World, spec: dict[str, Any], index: int = 0) -> Any:
        return EntityBuilder.create_entity(world, spec, index)

    @classmethod
    def spawn(cls, world: World, objects_spec: list[dict[str, Any]] | None = None) -> None:
        EntityBuilder.spawn(world, objects_spec)

    @classmethod
    def post_build(cls, world: World, cfg: dict[str, Any]) -> None:
        CameraBuilder.build(world, cfg)
        InputBuilder.build(world, cfg)

    _parse_rgba = staticmethod(parse_rgba)
    _parse_vec3 = staticmethod(parse_vec3)
    _parse_scale = staticmethod(parse_scale)
    _add_transformed_colliders = staticmethod(Env3DBuilder.add_transformed_colliders)


__all__ = [
    'deep_merge_spec',
    'WorldBuilder',
]
