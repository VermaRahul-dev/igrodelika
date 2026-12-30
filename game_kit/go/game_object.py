from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from math_kit import Transform

from .components.audio_emitter import AudioEmitter
from .components.grid_body import GridBody
from .components.info import DEFAULT_TYPE_PRESET, ENTITY_TYPE_DEFAULTS, ObjectInfo
from .components.physics_body import PhysicsBody
from .components.protocols import Attachable, Detachable, Updatable
from .components.trigger_zone import TriggerZone
from .tracked_props import TrackedProps

DIRTY_POS: int = 1
DIRTY_TRANSFORM: int = 2
DIRTY_ANIM: int = 4
DIRTY_VISUAL: int = 8
DIRTY_ALL: int = 15


@dataclass(slots=True, kw_only=True)
class GameObject:
    """Unified component-based simulation entity for 2D, tile, and 3D worlds."""

    # --- 1. Identity & Metadata ---
    info: ObjectInfo = field(default_factory=ObjectInfo)

    # --- 2. Spatial & Physics ---
    transform: Transform = field(default_factory=Transform)
    transform_start: Transform | None = None
    physics: PhysicsBody | None = None
    grid: GridBody | None = None
    navigator: Updatable | None = None

    # --- 3. Representation & Audio ---
    visual2d: Any = None
    visual3d: Any = None
    facing: Updatable | None = None
    audio: AudioEmitter | None = None

    # --- 4. Camera, AI & Triggers ---
    camera: Any = None
    ai: Updatable | None = None
    trigger: TriggerZone | None = None
    modifiers: Updatable | None = None

    # --- 5. Lifecycle & Custom State ---
    age: float = 0.0
    lifetime: float | None = None
    max_lifetime: float | None = field(default=None, init=False)
    destroyed: bool = False
    auto_remove: bool | None = None

    _props: TrackedProps = field(init=False, repr=False)
    _dirty_mask: int = field(default=DIRTY_ALL, init=False, repr=False)
    _view: Any = field(default=None, init=False, repr=False)

    def __post_init__(self) -> None:
        self._props = TrackedProps(self._mark_dirty, dirty_mask=DIRTY_VISUAL)

        _, _, _, default_auto_remove = ENTITY_TYPE_DEFAULTS.get(
            self.info.entity_type, DEFAULT_TYPE_PRESET
        )
        if self.auto_remove is None:
            self.auto_remove = True if self.lifetime is not None else default_auto_remove

        self.max_lifetime = self.lifetime
        self.transform.on_dirty = self._mark_dirty

        if self.transform_start is None:
            self.transform_start = Transform(
                translation=self.transform.position,
                rotation=self.transform.rotation,
                scale=self.transform.scale,
            )

        if self.visual3d is not None:
            self.visual3d.on_clip_changed = self._on_visual_state_changed

        for comp in self._iter_components():
            if isinstance(comp, Attachable):
                comp.on_attach(self)

        self.sync_state()
        self._dirty_mask = DIRTY_ALL

    def _iter_components(self) -> tuple[Any, ...]:
        return (
            self.physics,
            self.grid,
            self.navigator,
            self.visual2d,
            self.visual3d,
            self.facing,
            self.audio,
            self.camera,
            self.ai,
            self.trigger,
            self.modifiers,
        )

    def _mark_dirty(self, mask: int) -> None:
        self._dirty_mask |= mask

    def consume_dirty(self, mask: int = DIRTY_ALL) -> int:
        active = self._dirty_mask & mask
        self._dirty_mask &= ~mask
        return active

    # --- Reactive props ---

    @property
    def props(self) -> TrackedProps:
        return self._props

    @props.setter
    def props(self, value: dict[str, Any] | None) -> None:
        self._props = TrackedProps(self._mark_dirty, dirty_mask=DIRTY_VISUAL, initial=value)
        self._mark_dirty(DIRTY_VISUAL)

    # --- State & Transform helpers ---

    def set_state(self, state: str, world: Any = None) -> None:
        """Update active visual state and synchronize collider & audio cues."""
        if self.visual2d is not None:
            self.visual2d.state = state
        if self.visual3d is not None:
            self.visual3d.state = state
        self.sync_state(world)

    def _on_visual_state_changed(self, state: str) -> None:
        self.sync_state()

    def sync_state(self, world: Any = None) -> None:
        """Synchronize PhysicsBody collider and AudioEmitter loop with current visual state."""
        active_state = (
            self.visual3d.state
            if self.visual3d is not None
            else (self.visual2d.state if self.visual2d is not None else 'idle')
        )
        if self.physics is not None:
            self.physics.sync_state(active_state)
        if self.audio is not None:
            self.audio.sync_state(active_state, self, world=world)

    def reset_transform(self) -> None:
        if self.transform_start is not None:
            self.transform.set_pos(*self.transform_start.position)
            self.transform.set_rotation(*self.transform_start.rotation)
            self.transform.set_scale(*self.transform_start.scale)

    # --- Lifecycle & Simulation ---

    @property
    def life_progress(self) -> float:
        if self.max_lifetime is None or self.max_lifetime <= 0.0:
            return 0.0
        return max(0.0, min(1.0, self.age / self.max_lifetime))

    def destroy(self, world: Any = None) -> None:
        if self.destroyed:
            return
        self.destroyed = True
        if self.audio is not None:
            self.audio.stop_loop()
            if self.audio.on_destroy is not None:
                self.audio.play_event('__destroy__', self, world=world)
        for comp in self._iter_components():
            if isinstance(comp, Detachable):
                comp.on_detach(self)

    def on_lifetime_expired(self, world: Any = None) -> None:
        """Hook invoked once when `lifetime` reaches zero."""

    def on_destroy(self, world: Any = None) -> None:
        """Lifecycle hook invoked by the world right before removing the entity."""

    def update(self, dt: float, world: Any = None) -> None:
        if self.destroyed:
            return

        self.age += dt
        if self.lifetime is not None:
            self.lifetime -= dt
            if self.lifetime <= 0.0:
                self.lifetime = None
                self.on_lifetime_expired(world)
                if self.auto_remove:
                    self.destroy(world)
                    return

        if self.ai is not None:
            self.ai.update(self, dt, world)

        if self.navigator is not None:
            self.navigator.update(self, dt, world)

        if self.grid is not None:
            self.grid.update(self, dt, world)

        if self.physics is not None:
            self.physics.integrate(self.transform, dt)

        if self.modifiers is not None:
            self.modifiers.update(self, dt, world)

        if self.facing is not None:
            self.facing.update(self, dt, world)

        if self.visual2d is not None:
            self.visual2d.update(dt)
        if self.visual3d is not None:
            self.visual3d.update(dt)

        self.sync_state(world)
        if self.audio is not None:
            self.audio.update(self, dt, world)


__all__ = [
    'DIRTY_POS',
    'DIRTY_TRANSFORM',
    'DIRTY_ANIM',
    'DIRTY_VISUAL',
    'DIRTY_ALL',
    'GameObject',
]
