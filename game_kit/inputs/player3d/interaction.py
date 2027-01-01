from __future__ import annotations

import math
from typing import Any


class Interaction3DHelper:
    """Handles 3D door toggling and physics prop grabbing, holding, and throwing."""

    def __init__(
        self,
        *,
        grab_distance: float = 2.6,
        hold_distance: float = 1.7,
        throw_impulse: float = 9.5,
    ) -> None:
        self.grab_distance: float = float(grab_distance)
        self.hold_distance: float = float(hold_distance)
        self.throw_impulse: float = float(throw_impulse)
        self.held_entity: Any = None
        self._held_had_gravity: bool = True

    @staticmethod
    def toggle_nearest_door(world: Any, actor: Any, max_distance: float):
        from game_kit.go.components.door import DoorComponent

        ax, ay, az = actor.transform.position
        best_pair = None
        best_d2 = max_distance * max_distance
        for ent in world.entities:
            if ent.destroyed or not isinstance(ent.modifiers, DoorComponent):
                continue
            door = ent.modifiers
            dx, dy, dz = door.anchor_pos
            d2 = (dx - ax) ** 2 + (dz - az) ** 2
            if not (best_d2 < d2) and not (door.door_height < abs(dy - ay)):
                best_d2 = d2
                best_pair = (ent, door)
        if best_pair is not None:
            best_pair[1].toggle()
            return best_pair[0]
        return None

    def try_grab_or_use(self, world: Any, actor: Any, cam: Any) -> bool:
        if self.held_entity is not None:
            self.release(throw=False)
            return True

        if actor is not None:
            door = self.toggle_nearest_door(world, actor, max_distance=self.grab_distance)
            if door is not None:
                return True

        col_sys = getattr(world, 'collision', None)
        ray_fn = getattr(col_sys, 'raycast', None)
        if cam is None or not callable(ray_fn):
            return False

        origin = (float(cam.x), float(cam.y), float(cam.z))
        hit = ray_fn(origin, cam.forward_vector, max_distance=self.grab_distance, include_triggers=False)
        if hit is None:
            return False

        target_ent, _dist, _norm = hit
        if target_ent is None or target_ent is actor or target_ent.destroyed:
            return False

        phys = getattr(target_ent, 'physics', None)
        rb = phys.rigid_body if phys is not None else None
        info = getattr(target_ent, 'info', None)
        tags = info.tags if info is not None else ()
        etype = info.entity_type if info is not None else ''

        is_grabbable = bool(
            target_ent.props.get('grabbable', False)
            or target_ent.props.get('pushable', False)
            or 'grabbable' in tags
            or 'prop' in tags
            or (rb is not None and etype == 'prop')
        )
        if not is_grabbable:
            return False

        self.held_entity = target_ent
        if rb is not None:
            self._held_had_gravity = bool(getattr(rb, 'use_gravity', True))
            if hasattr(rb, 'use_gravity'):
                rb.use_gravity = False
            rb.speed_x = 0.0
            rb.speed_y = 0.0
            rb.speed_z = 0.0
        return True

    def release(self, *, throw: bool = False, cam: Any = None) -> None:
        ent = self.held_entity
        self.held_entity = None
        if ent is None or ent.destroyed:
            return

        phys = getattr(ent, 'physics', None)
        rb = phys.rigid_body if phys is not None else None
        if rb is not None:
            if hasattr(rb, 'use_gravity'):
                rb.use_gravity = self._held_had_gravity
            if throw and cam is not None:
                fx, fy, fz = cam.forward_vector
                rb.add_impulse(
                    fx * rb.mass * self.throw_impulse,
                    fy * rb.mass * self.throw_impulse,
                    fz * rb.mass * self.throw_impulse,
                )

    def update_held(self, dt: float, cam: Any) -> None:
        ent = self.held_entity
        if ent is None:
            return
        if ent.destroyed or cam is None:
            self.held_entity = None
            return

        fx, fy, fz = cam.forward_vector
        tx = float(cam.x) + fx * self.hold_distance
        ty = float(cam.y) + fy * self.hold_distance - 0.15
        tz = float(cam.z) + fz * self.hold_distance

        dx = tx - ent.transform.tx
        dy = ty - ent.transform.ty
        dz = tz - ent.transform.tz
        if math.sqrt(dx * dx + dy * dy + dz * dz) > self.grab_distance * 1.6:
            self.release(throw=False)
            return

        phys = getattr(ent, 'physics', None)
        rb = phys.rigid_body if phys is not None else None
        if rb is not None:
            pull = min(18.0, 1.0 / max(dt, 1e-3))
            rb.speed_x = dx * pull
            rb.speed_y = dy * pull
            rb.speed_z = dz * pull
        else:
            blend = min(1.0, 15.0 * dt)
            ent.transform.tx += dx * blend
            ent.transform.ty += dy * blend
            ent.transform.tz += dz * blend
