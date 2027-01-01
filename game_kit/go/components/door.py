from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import Any

from game_kit.go.builder import GameObjectBuilder
from game_kit.go.components.appearance3d import Appearance3D
from game_kit.go.components.info import ObjectInfo
from game_kit.go.components.physics_body import PhysicsBody
from game_kit.go.game_object import GameObject
from math_kit import Collider3D, Transform


@dataclass(slots=True)
class DoorComponent:
    """Interactive 3D door modifier supporting swing, slide_side, slide_up, double_slide & revolving doors."""

    door_type: str = 'swing'
    door_width: float = 1.2
    door_height: float = 2.2
    door_thickness: float = 0.08
    door_speed: float = 2.5
    open_angle: float = 90.0
    slide_dir: float = 1.0
    swing_away: bool = False
    door_closer: bool = True
    push_power: float = 0.0
    auto_open: bool = False
    trigger_radius: float = 2.4
    anchor_pos: tuple[float, float, float] = (0.0, 0.0, 0.0)
    base_yaw: float = 0.0

    is_open: bool = field(default=False, init=False)
    is_jammed: bool = field(default=False, init=False)
    progress: float = field(default=0.0, init=False)
    target_progress: float = field(default=0.0, init=False)
    spin_angle: float = field(default=0.0, init=False)
    _active_open_angle: float = field(default=90.0, init=False)
    _second_leaf: GameObject | None = field(default=None, init=False)
    _second_leaf_model: Any = field(default=None, init=False)

    def __post_init__(self) -> None:
        self._active_open_angle = float(self.open_angle)

    def _local_to_world(self, lx: float, ly: float, lz: float) -> tuple[float, float, float]:
        rad = math.radians(self.base_yaw)
        c, s = math.cos(rad), math.sin(rad)
        ax, ay, az = self.anchor_pos
        return (ax + lx * c + lz * s, ay + ly, az - lx * s + lz * c)

    @staticmethod
    def build_leaf_collider(
        door_type: str,
        width: float,
        height: float,
        thickness: float,
        *,
        model: Any = None,
    ) -> Collider3D:
        col_d = max(thickness, 0.34)
        if door_type != 'swing':
            return Collider3D.aabb(size=(width, height, col_d), offset=(0.0, height * 0.5, 0.0))

        b = getattr(model, 'bounding', None)
        if isinstance(b, (tuple, list)) and len(b) >= 6:
            min_x, min_y, min_z, max_x, max_y, max_z = (float(v) for v in b[:6])
        else:
            min_x, min_y, min_z = 0.0, 0.0, -col_d * 0.5
            max_x, max_y, max_z = width, height, col_d * 0.5

        span_x = max_x - min_x
        span_y = max_y - min_y
        cz = 0.5 * (min_z + max_z)

        r = max(min(span_x, max_z - min_z) * 0.65, 0.12)
        cols = max(5, int(math.ceil(span_x / (r * 1.1))))
        rows = max(4, int(math.ceil(span_y / (r * 1.2))))
        parts: list[Collider3D] = []

        x0, x1 = min_x + r * 0.5, max_x - r * 0.5
        y0, y1 = min_y + r * 0.7, max_y - r * 0.7

        for ix in range(cols):
            lx = x0 + (x1 - x0) * (ix / max(1, cols - 1))
            for iy in range(rows):
                ly = y0 + (y1 - y0) * (iy / max(1, rows - 1))
                parts.append(Collider3D.sphere(r, offset=(lx, ly, cz)))

        return Collider3D.complex(parts)

    @classmethod
    def build(cls, cfg: dict[str, Any]) -> GameObject:
        """Factory registered in `GameObjectBuilder` for `entity_type: door`."""
        from asset_kit.manager.asset_manager import AssetManager
        from graphic_kit.g3d.factories import ArchitectureFactory

        raw_pos = cfg.get('position') or cfg.get('pos') or (cfg.get('x', 0.0), cfg.get('y', 0.0), cfg.get('z', 0.0))
        ax = float(raw_pos[0]) if len(raw_pos) >= 1 else 0.0
        ay = float(raw_pos[1]) if len(raw_pos) >= 2 else 0.0
        az = float(raw_pos[2]) if len(raw_pos) >= 3 else 0.0

        base_yaw = float(cfg.get('ry', cfg.get('angle', 0.0)))
        if str(cfg.get('axis', '')).strip().lower() == 'zy':
            base_yaw += 90.0

        door_type = str(cfg.get('door_type', 'swing')).strip().lower()
        w = float(cfg.get('width', 1.2))
        h = float(cfg.get('height', 2.2))
        t = float(cfg.get('thickness', 0.08))

        tex = cfg.get('texture')
        if isinstance(tex, str) and tex.strip():
            tex = AssetManager.default().load_texture(tex.strip())

        raw_col = cfg.get('color')
        if isinstance(raw_col, (list, tuple)) and len(raw_col) >= 3:
            color = (
                float(raw_col[0]),
                float(raw_col[1]),
                float(raw_col[2]),
                float(raw_col[3]) if len(raw_col) >= 4 else 1.0,
            )
        else:
            color = (1.0, 1.0, 1.0, 1.0) if tex is not None else (0.55, 0.35, 0.18, 1.0)

        auto_open_raw = cfg.get('auto_open')
        auto_open = bool(auto_open_raw) if auto_open_raw is not None else (door_type in ('double_slide', 'revolving'))

        comp = cls(
            door_type=door_type,
            door_width=w,
            door_height=h,
            door_thickness=t,
            door_speed=float(cfg.get('speed', 2.5)),
            open_angle=float(cfg.get('open_angle', 90.0)),
            slide_dir=1.0 if float(cfg.get('slide_dir', 1.0)) >= 0.0 else -1.0,
            swing_away=bool(cfg.get('swing_away', False)),
            door_closer=bool(cfg.get('door_closer', True)),
            push_power=max(0.0, float(cfg.get('push_power', 0.0))),
            auto_open=auto_open,
            trigger_radius=float(cfg.get('trigger_radius', 2.4)),
            anchor_pos=(ax, ay, az),
            base_yaw=base_yaw,
        )

        custom_model = cfg.get('model')
        if door_type == 'swing':
            m = custom_model or ArchitectureFactory.door_leaf(w, h, t, pivot='hinge', texture=tex, color=color)
            # build_box_mesh(pivot='hinge') даёт origin на петлях (X=0), створка в +X (0..w).
            # Ставим origin (петли) на левый край проёма: -w/2 от центра якоря.
            start_pos = comp._local_to_world(-w * 0.5, 0.0, 0.0)
            col = cls.build_leaf_collider(door_type, w, h, t, model=m)
        elif door_type in ('slide_side', 'slide_up'):
            m = custom_model or ArchitectureFactory.door_leaf(w, h, t, pivot='center', texture=tex, color=color)
            start_pos = comp._local_to_world(0.0, 0.0, 0.0)
            col = cls.build_leaf_collider(door_type, w, h, t, model=m)
        elif door_type == 'double_slide':
            half_w = w * 0.5
            m = custom_model or ArchitectureFactory.door_leaf(half_w, h, t, pivot='center', texture=tex, color=color)
            comp._second_leaf_model = m
            start_pos = comp._local_to_world(-half_w * 0.5, 0.0, 0.0)
            col = cls.build_leaf_collider(door_type, half_w, h, t, model=m)
        else:
            radius = w * 0.5
            m = custom_model or ArchitectureFactory.revolving_door(
                radius=radius, height=h, wings=4, thickness=t, texture=tex, color=color,
            )
            r = max(t * 0.7, 0.10)
            steps = max(3, int(math.ceil(radius / (r * 1.2))))
            rows = max(4, int(math.ceil(h / (r * 1.3))))
            wing_parts: list[Collider3D] = []
            for w_idx in range(4):
                ang = w_idx * (math.pi * 0.5)
                ca, sa = math.cos(ang), math.sin(ang)
                for s_idx in range(1, steps + 1):
                    dist = (radius - r * 0.5) * (s_idx / steps)
                    lx, lz = ca * dist, sa * dist
                    for iy in range(rows):
                        ly = r * 0.8 + (h - r * 1.6) * (iy / max(1, rows - 1))
                        wing_parts.append(Collider3D.sphere(r, offset=(lx, ly, lz)))
            start_pos = (ax, ay, az)
            col = Collider3D.complex(wing_parts)

        raw_id = str(cfg.get('entity_id') or cfg.get('id') or 'door')
        tags = set(cfg.get('tags') or ())
        tags.add('door')

        obj = GameObject(
            info=ObjectInfo(
                entity_id=raw_id,
                name=str(cfg.get('name') or raw_id),
                kind=str(cfg.get('kind') or 'door'),
                entity_type='door',
                tags=tags,
            ),
            transform=Transform(x=start_pos[0], y=start_pos[1], z=start_pos[2], ry=base_yaw),
            physics=PhysicsBody(collider=col, is_3d=True),
            visual3d=Appearance3D(model=m),
            modifiers=comp,
        )

        initial_progress = float(cfg.get('progress', cfg.get('open_ratio', 0.0)))
        if initial_progress > 0.0:
            comp.set_progress(obj, initial_progress, instant=True)

        return obj

    def open(self) -> None:
        self.is_open = True
        self.target_progress = 1.0
        self.is_jammed = False

    def close(self) -> None:
        self.is_open = False
        self.target_progress = 0.0
        self.is_jammed = False

    def set_progress(self, owner: GameObject, value: float, *, instant: bool = False) -> None:
        clamped = max(0.0, min(1.0, float(value)))
        self.target_progress = clamped
        self.is_open = clamped > 0.01
        self.is_jammed = False
        if instant:
            self.progress = clamped
            self._apply_progress(owner, clamped)

    def toggle(self) -> bool:
        if not self.door_closer and self.is_jammed:
            self.is_open = 0.4 > self.progress
        else:
            self.is_open = not self.is_open
        self.target_progress = 1.0 if self.is_open else 0.0
        self.is_jammed = False
        return self.is_open

    def interact(self, owner: GameObject | None = None, *, peek: bool = False, peek_ratio: float = 0.45) -> float:
        ratio = max(0.1, min(0.95, float(peek_ratio)))
        if peek:
            if 0.05 > self.target_progress or self.target_progress > ratio + 0.15:
                if owner is not None:
                    self.set_progress(owner, ratio, instant=False)
                else:
                    self.target_progress = ratio
                    self.is_open = True
                    self.is_jammed = False
            else:
                self.close()
        else:
            if not self.door_closer and self.is_jammed:
                if 0.4 > self.progress:
                    self.open()
                else:
                    self.close()
            elif self.target_progress > 0.05:
                self.close()
            else:
                self.open()
        return self.target_progress

    def _ensure_second_leaf(self, owner: GameObject, world: Any) -> GameObject | None:
        if self.door_type != 'double_slide' or world is None:
            return None
        if self._second_leaf is not None:
            return self._second_leaf

        half_w = self.door_width * 0.5
        wx, wy, wz = self._local_to_world(half_w * 0.5, 0.0, 0.0)
        leaf2 = GameObject(
            info=ObjectInfo(
                entity_id=f'{owner.info.entity_id}_leaf_r',
                name=f'{owner.info.name}_leaf_r',
                kind='door_leaf',
                entity_type='door',
                tags={'door'},
            ),
            transform=Transform(x=wx, y=wy, z=wz, ry=self.base_yaw),
            physics=PhysicsBody(
                collider=Collider3D.aabb(
                    size=(half_w, self.door_height, max(self.door_thickness, 0.34)),
                    offset=(0.0, self.door_height * 0.5, 0.0),
                ),
                is_3d=True,
            ),
            visual3d=Appearance3D(model=self._second_leaf_model),
        )
        world.add_entity(leaf2)
        self._second_leaf = leaf2
        if self.progress > 0.0:
            self._apply_progress(owner, self.progress)
        return leaf2

    def _find_nearest_actor(self, world: Any) -> GameObject | None:
        if world is None:
            return None
        ax, ay, az = self.anchor_pos
        r2 = self.trigger_radius * self.trigger_radius
        best_ent: GameObject | None = None
        best_d2 = r2
        for ent in world.entities:
            if ent.destroyed or 'door' in ent.info.tags or ent.info.entity_type == 'decoration':
                continue
            dx = ent.transform.tx - ax
            dz = ent.transform.tz - az
            d2 = dx * dx + dz * dz
            if best_d2 >= d2 and self.door_height >= abs(ent.transform.ty - ay):
                best_d2 = d2
                best_ent = ent
        return best_ent

    def _choose_swing_direction(self, world: Any) -> None:
        if not self.swing_away or world is None:
            self._active_open_angle = self.open_angle
            return
        actor = self._find_nearest_actor(world)
        if actor is None:
            self._active_open_angle = self.open_angle
            return

        ax, _, az = self.anchor_pos
        dx = actor.transform.tx - ax
        dz = actor.transform.tz - az
        rad = math.radians(self.base_yaw)
        side = dx * math.sin(rad) + dz * math.cos(rad)
        mag = abs(self.open_angle)
        self._active_open_angle = -mag if side >= 0.0 else mag

    def _apply_progress(self, owner: GameObject, progress: float) -> None:
        t = progress * progress * (3.0 - 2.0 * progress)

        if self.door_type == 'swing':
            owner.transform.ry = self.base_yaw + self._active_open_angle * t
        elif self.door_type == 'slide_side':
            # сдвиг больше ширины створки, чтобы она полностью уходила за проём
            shift_x = self.slide_dir * (self.door_width * 1.10) * t
            owner.transform.set_pos(*self._local_to_world(shift_x, 0.0, 0.0))
        elif self.door_type == 'slide_up':
            # поднимаем выше высоты проёма
            shift_y = (self.door_height * 1.10) * t
            owner.transform.set_pos(*self._local_to_world(0.0, shift_y, 0.0))
        elif self.door_type == 'double_slide':
            half_w = self.door_width * 0.5
            travel = half_w * 1.05 * t
            owner.transform.set_pos(*self._local_to_world(-(half_w * 0.5 + travel), 0.0, 0.0))
            if self._second_leaf is not None:
                self._second_leaf.transform.set_pos(*self._local_to_world(half_w * 0.5 + travel, 0.0, 0.0))

    def _resolve_leaf_obstruction(self, owner: GameObject, world: Any, dt: float, *, closing: bool) -> bool:
        if world is None:
            return False

        leaves: list[GameObject] = [owner]
        if self._second_leaf is not None:
            leaves.append(self._second_leaf)

        static_cols = getattr(world.collision, 'static_colliders', ()) or ()

        def _is_blocked_by_static(ent_col: Any, tf: Any) -> bool:
            for scol in static_cols:
                if scol is None:
                    continue
                # CollisionResolver3D.static_colliders — список AABB3D-кортежей;
                # на случай Collider3D-объектов тоже поддерживаем.
                if isinstance(scol, tuple):
                    hit = ent_col.collide_aabb(tf, scol)[0]
                    if hit:
                        return True
                else:
                    if getattr(scol, 'is_trigger', False):
                        continue
                    hit = ent_col.collide(tf, scol, Transform())[0]
                    if hit:
                        return True
            return False

        for ent in world.entities:
            if ent.destroyed or ent is owner or ent is self._second_leaf or 'door' in ent.info.tags:
                continue
            ent_col = ent.physics.collider if ent.physics is not None else None
            if ent_col is None or ent_col.is_trigger:
                continue

            for leaf in leaves:
                leaf_col = leaf.physics.collider if leaf.physics is not None else None
                if leaf_col is None:
                    continue

                collided, nx, _ny, nz, depth = leaf_col.collide(leaf.transform, ent_col, ent.transform)
                if not collided or 1e-4 >= depth:
                    continue

                if self.door_type == 'slide_up' and closing:
                    return True

                ent_rb = ent.physics.rigid_body if ent.physics is not None else None
                if ent_rb is None or 0.0 >= self.push_power:
                    return True

                max_push = max(0.01, self.door_speed * self.push_power * dt)
                horiz_len = math.hypot(nx, nz)
                if 1e-5 >= horiz_len or depth > max_push:
                    return True

                hx, hz = -nx / horiz_len, -nz / horiz_len
                old_x, old_z = ent.transform.tx, ent.transform.tz
                ent.transform.tx = old_x + hx * depth
                ent.transform.tz = old_z + hz * depth

                if _is_blocked_by_static(ent_col, ent.transform):
                    ent.transform.tx = old_x
                    ent.transform.tz = old_z
                    return True

        return False

    def update(self, owner: GameObject, dt: float, world: Any = None) -> None:
        if self.door_type == 'double_slide':
            self._ensure_second_leaf(owner, world)

        if self.auto_open:
            want_open = self._find_nearest_actor(world) is not None
            if want_open != self.is_open:
                self.is_open = want_open
                self.target_progress = 1.0 if want_open else 0.0
                self.is_jammed = False

        if self.door_type == 'revolving':
            if self.is_open or not self.auto_open:
                prev_ry = owner.transform.ry
                self.spin_angle = (self.spin_angle + self.door_speed * 45.0 * dt) % 360.0
                owner.transform.ry = self.base_yaw + self.spin_angle
                if self._resolve_leaf_obstruction(owner, world, dt, closing=False):
                    owner.transform.ry = prev_ry
            return

        target = self.target_progress
        if 1e-4 >= abs(self.progress - target):
            return

        if 1e-4 >= self.progress and target > 0.0 and self.door_type == 'swing':
            self._choose_swing_direction(world)

        prev_progress = self.progress
        prev_pos = owner.transform.position
        prev_ry = owner.transform.ry
        prev_pos2 = self._second_leaf.transform.position if self._second_leaf is not None else None

        closing = self.progress > target
        step = self.door_speed * dt
        self.progress = max(target, self.progress - step) if closing else min(target, self.progress + step)

        self._apply_progress(owner, self.progress)

        if self._resolve_leaf_obstruction(owner, world, dt, closing=closing):
            self.progress = prev_progress
            owner.transform.set_pos(*prev_pos)
            owner.transform.ry = prev_ry
            if self._second_leaf is not None and prev_pos2 is not None:
                self._second_leaf.transform.set_pos(*prev_pos2)
            self.is_jammed = True
            if not self.door_closer:
                self.target_progress = self.progress
        else:
            self.is_jammed = False


GameObjectBuilder.register('door', DoorComponent.build)

__all__ = ['DoorComponent']