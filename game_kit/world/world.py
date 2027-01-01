from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from typing import Any

from .components.collision_resolver import BaseCollisionResolver, NullCollisionResolver
from .components.environment import WorldEnvironment
from .components.fog_system import FogSystem
from .components.selection import SelectionManager
from .components.spawner_system import SpawnerSystem
from .components.teams import TeamManager
from .components.trigger_system import TriggerSystem
from .protocols import EntityDespawnedEvent, EntitySpawnedEvent, WorldCommand
from .components.registry import EntityRegistry


class World:
    """Unified component-based simulation world without inheritance mixins."""

    def __init__(
        self,
        *,
        mode: str = '3d',
        team_count: int = 2,
        selection_enabled: bool = False,
        time_scale: float = 1.0,
        paused: bool = False,
    ) -> None:
        self.time: float = 0.0
        self.time_scale: float = float(time_scale)
        self.paused: bool = bool(paused)

        # --- Core World Components ---
        self.environment: WorldEnvironment = WorldEnvironment(mode=mode)
        self.entities: EntityRegistry = EntityRegistry()
        self.teams: TeamManager = TeamManager(team_count=team_count)
        self.selection_enabled: bool = bool(selection_enabled)
        self.selection: SelectionManager | None = (
            SelectionManager() if self.selection_enabled else None
        )
        self.collision: BaseCollisionResolver = NullCollisionResolver(self)

        # --- Pluggable Simulation Systems ---
        self.triggers: TriggerSystem = TriggerSystem()
        self.spawners: SpawnerSystem = SpawnerSystem()
        self.fog: FogSystem = FogSystem()
        self.hazards: Any = None
        self.ai: Any = None
        self.active_camera: Any = None

        # --- Optional Multi-Map Storage ---
        self.maps: dict[str, Any] = {}
        self.active_map_name: str = 'default'

        # --- Manifest Metadata & Event/Command Buses ---
        self.metadata: dict[str, Any] = {}
        self.object_types: dict[str, dict[str, Any]] = {}
        self._builder_cls: Any = None

        self._commands: list[WorldCommand] = []
        self._events: list[Any] = []
        self._listeners: dict[type, list[Callable[[Any], None]]] = defaultdict(list)

    @property
    def active_map(self) -> Any | None:
        return self.maps.get(self.active_map_name)

    # ------------------------------------------------------------------ #
    # Lifecycle & Runtime Spawning
    # ------------------------------------------------------------------ #

    def clear(
        self,
        *,
        maps: bool = True,
        entities: bool = True,
        queues: bool = True,
        reset_time: bool = True,
    ) -> None:
        if reset_time:
            self.time = 0.0
        if queues:
            self._commands.clear()
            self._events.clear()
        if maps:
            self.maps.clear()
            self.active_map_name = 'default'
        if entities:
            self.clear_entities()
            self.collision.clear()
            self.environment.clear()
            self.triggers.clear()
            self.spawners.clear()
            self.fog.clear()

    def spawn_entity(self, type_name: str, **overrides: Any) -> Any:
        from .builder.world_builder import WorldBuilder

        builder_cls = self._builder_cls or WorldBuilder
        return builder_cls.spawn_entity(self, type_name, **overrides)

    def respawn(self, objects_spec: list[dict[str, Any]] | None = None) -> None:
        from .builder.world_builder import WorldBuilder

        builder_cls = self._builder_cls or WorldBuilder
        spec = objects_spec if objects_spec is not None else (
            self.metadata.get('spawn') if 'spawn' in self.metadata else self.metadata.get('objects')
        )
        builder_cls.spawn(self, spec)

    def spawn_default(self) -> None:
        """Hook overridden by concrete games when `spawn` is omitted in manifest."""

    def on_spawned(self) -> None:
        """Lifecycle hook invoked right after initial entities are spawned."""

    # ------------------------------------------------------------------ #
    # Unified Tick Pipeline
    # ------------------------------------------------------------------ #

    def update(self, dt: float) -> None:
        if self.paused or not (dt > 0.0):
            return
        scaled_dt = dt * self.time_scale
        self.time += scaled_dt

        # 1. Execute queued commands (from player input and previous-tick AI)
        if self._commands:
            cmds, self._commands = self._commands, []
            for cmd in cmds:
                self.handle_command(cmd)

        # 2. Advance wave spawners & global environment
        self.spawners.update(scaled_dt, self)
        self.environment.update(scaled_dt)
        self.environment.apply_forces(self.entities, scaled_dt)

        # 3. Evaluate spatial trigger zones (fog clouds, poison, speed zones)
        self.triggers.update(self)

        # 4. Run unit-level & team-level AI sensors and decision scripts
        if self.ai is not None:
            self.ai.update(scaled_dt, self)
        team_cmds = self.teams.collect_commands(scaled_dt, self)
        if team_cmds:
            self._commands.extend(team_cmds)

        # 5. Domain-specific hook & per-entity simulation
        self.update_world(scaled_dt)
        for entity in list(self.entities):
            if not entity.destroyed:
                entity.update(scaled_dt, self)

        # 6. Sync spatial index, resolve collisions, hazards, and fog of war
        self.entities.sync_spatial_index()
        self.collision.resolve()

        if self.hazards is not None and self.active_map is not None:
            self.hazards.update(self.active_map, scaled_dt, self)
        self.fog.update(self)

        # 7. Cleanup destroyed entities, dispatch events, and update camera
        self.prune_destroyed()
        self.flush_events()
        if self.active_camera is not None:
            self.active_camera.update(scaled_dt, self)

    def update_world(self, dt: float) -> None:
        """Optional hook for game-specific rules (scoring, win/loss checks)."""

    # ------------------------------------------------------------------ #
    # Commands & Events
    # ------------------------------------------------------------------ #

    def handle_command(self, command: WorldCommand) -> None:
        """Execute a single queued command."""

    def send_command(self, command: WorldCommand) -> None:
        self._commands.append(command)

    def on(self, event_type: type, handler: Callable[[Any], None]) -> Callable[[Any], None]:
        self._listeners[event_type].append(handler)
        return handler

    def off(self, event_type: type, handler: Callable[[Any], None]) -> None:
        handlers = self._listeners.get(event_type)
        if handlers and handler in handlers:
            handlers.remove(handler)

    def emit_event(self, event: Any) -> None:
        self._events.append(event)

    def drain_events(self) -> list[Any]:
        events, self._events = self._events, []
        return events

    def flush_events(self) -> None:
        for ev in self.drain_events():
            for cls in type(ev).__mro__:
                for handler in self._listeners.get(cls, ()):
                    handler(ev)
            self.teams.dispatch_event(ev, self)

    # ------------------------------------------------------------------ #
    # Entities
    # ------------------------------------------------------------------ #

    def add_entity(self, entity: Any) -> Any:
        eid = entity.info.entity_id
        self.entities.add(entity)
        self.emit_event(EntitySpawnedEvent(entity_id=eid))
        return entity

    def remove_entity(self, entity_id: str) -> None:
        if self.selection is not None:
            self.selection.remove(entity_id)
        if self.entities.get(entity_id) is not None:
            self.entities.remove(entity_id)
            self.emit_event(EntityDespawnedEvent(entity_id=entity_id))

    def prune_destroyed(self) -> None:
        to_remove = [e for e in self.entities if e.destroyed]
        for entity in to_remove:
            entity.on_destroy(self)
            self.remove_entity(entity.info.entity_id)

    def clear_entities(self) -> None:
        if self.selection is not None:
            self.selection.clear()
        self.entities.clear()


__all__ = [
    'World',
]
