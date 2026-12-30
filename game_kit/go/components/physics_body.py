from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from math_kit import Collider2D, Collider3D, RigidBody

@dataclass(slots=True)
class PhysicsBody:
    """Unified physics and collision component supporting per-state collider switching."""

    rigid_body: RigidBody | None = None
    collider: Collider2D | Collider3D | None = None
    default_collider: Collider2D | Collider3D | None = None
    colliders_by_state: dict[str, Collider2D | Collider3D] = field(default_factory=dict)
    is_3d: bool = False

    def __post_init__(self) -> None:
        if self.colliders_by_state:
            self.colliders_by_state = {
                str(k).strip().lower(): v for k, v in self.colliders_by_state.items()
            }
        if self.default_collider is None:
            self.default_collider = self.collider
        if self.collider is None and self.default_collider is not None:
            self.collider = self.default_collider
        if isinstance(self.collider, Collider3D):
            self.is_3d = True

    def sync_state(self, state: str) -> None:
        """Switch active collider when animation/visual state changes."""
        if not self.colliders_by_state:
            return
        target = self.colliders_by_state.get(state.strip().lower(), self.default_collider)
        if target is not None:
            self.collider = target

    def integrate(self, transform: Any, dt: float) -> None:
        """Advance rigid body kinematics on `transform`."""
        if self.rigid_body is None or dt <= 0.0:
            return
        if self.is_3d:
            self.rigid_body.update_physics(transform, dt)
        else:
            self.rigid_body.update_physics_2d(transform, dt)

__all__ = [
    'PhysicsBody',
]
