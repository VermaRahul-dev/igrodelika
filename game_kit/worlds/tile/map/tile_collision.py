from __future__ import annotations

import math
from typing import Any

from math_kit import Collider2D
from math_kit.geometry2d import (
    broadphase_circles,
    collide_circle_aabb,
    collide_circle_polygon,
    collide_circles,
    collide_polygons_concave,
)

def _collider_metrics(obj: Any) -> tuple[Collider2D | None, float, float, float]:
    """Return `(collider, cx, cy, broadphase_radius)` for a grid-attached `GameObject`."""
    col: Collider2D | None = obj.physics.collider if obj.physics is not None else None
    if obj.grid is not None:
        fp_r, fp_c = obj.grid.footprint
        cx = obj.grid.col + fp_c * 0.5
        cy = obj.grid.row + fp_r * 0.5
    else:
        cx = obj.transform.tx + 0.5
        cy = obj.transform.ty + 0.5

    if col is None:
        return None, cx, cy, 0.5

    cx += col.offset_x
    cy += col.offset_y

    if col.shape == 'circle':
        r = col.radius
    elif col.shape == 'box':
        r = math.hypot(col.half_w, col.half_h)
    else:
        r = 0.5
    return col, cx, cy, r

def _box_world_polygon(cx: float, cy: float, half_w: float, half_h: float, angle_deg: float) -> list[tuple[float, float]]:
    local = [(-half_w, -half_h), (half_w, -half_h), (half_w, half_h), (-half_w, half_h)]
    if 1e-4 > abs(angle_deg):
        return [(cx + lx, cy + ly) for lx, ly in local]
    rad = math.radians(angle_deg)
    cos_a, sin_a = math.cos(rad), math.sin(rad)
    return [(cx + lx * cos_a - ly * sin_a, cy + lx * sin_a + ly * cos_a) for lx, ly in local]

class TileCollisionSystem:
    """Thin collision adapter connecting grid `GameObject` instances (`Collider2D`) and `TileMap`."""

    @staticmethod
    def check_collision(obj1: Any, obj2: Any) -> tuple[bool, float, float, float]:
        """Check collision between two `GameObject` instances via `Collider2D`."""
        c1, x1, y1, r1 = _collider_metrics(obj1)
        c2, x2, y2, r2 = _collider_metrics(obj2)
        if c1 is None or c2 is None:
            return False, 0.0, 0.0, 0.0

        is_circle1 = c1.shape == 'circle'
        is_circle2 = c2.shape == 'circle'

        if is_circle1 and is_circle2:
            return collide_circles(x1, y1, r1, x2, y2, r2)

        if not broadphase_circles(x1, y1, r1, x2, y2, r2):
            return False, 0.0, 0.0, 0.0

        ang1 = obj1.transform.rz
        ang2 = obj2.transform.rz

        if is_circle1 and c2.shape == 'box' and 1e-4 > abs(ang2):
            return collide_circle_aabb(
                x1, y1, r1,
                x2 - c2.half_w, y2 - c2.half_h,
                x2 + c2.half_w, y2 + c2.half_h,
            )

        if c1.shape == 'box' and is_circle2 and 1e-4 > abs(ang1):
            hit, nx, ny, pen = collide_circle_aabb(
                x2, y2, r2,
                x1 - c1.half_w, y1 - c1.half_h,
                x1 + c1.half_w, y1 + c1.half_h,
            )
            return hit, -nx, -ny, pen

        if is_circle1 and c2.shape == 'box':
            poly2 = _box_world_polygon(x2, y2, c2.half_w, c2.half_h, ang2)
            return collide_circle_polygon(x1, y1, r1, poly2)

        if c1.shape == 'box' and is_circle2:
            poly1 = _box_world_polygon(x1, y1, c1.half_w, c1.half_h, ang1)
            hit, nx, ny, pen = collide_circle_polygon(x2, y2, r2, poly1)
            return hit, -nx, -ny, pen

        poly1 = _box_world_polygon(x1, y1, c1.half_w, c1.half_h, ang1)
        poly2 = _box_world_polygon(x2, y2, c2.half_w, c2.half_h, ang2)
        if collide_polygons_concave(poly1, poly2):
            dx, dy = x1 - x2, y1 - y2
            dist = math.hypot(dx, dy)
            sum_r = r1 + r2
            if dist > 0.0:
                return True, dx / dist, dy / dist, max(0.05, sum_r - dist)
            return True, 0.0, 1.0, max(0.05, sum_r)

        return False, 0.0, 0.0, 0.0

    @staticmethod
    def check_tilemap_walls(
        circle_obj: Any,
        tile_map: Any,
        *,
        domain: str = 'ground',
    ) -> list[tuple[int, int, float, float, float]]:
        """Check collision between a circular `GameObject` and impassable tiles in `TileMap`."""
        col, cx, cy, cr = _collider_metrics(circle_obj)
        if col is None:
            return []

        min_c = int(math.floor(cx - cr))
        max_c = int(math.floor(cx + cr))
        min_r = int(math.floor(cy - cr))
        max_r = int(math.floor(cy + cr))

        contacts: list[tuple[int, int, float, float, float]] = []

        for r in range(min_r, max_r + 1):
            for c in range(min_c, max_c + 1):
                if not tile_map.in_bounds(r, c):
                    continue
                if tile_map.is_passable(r, c, domain=domain, ignore_objects=True):
                    continue

                hit, nx, ny, pen = collide_circle_aabb(
                    cx, cy, cr,
                    float(c), float(r), float(c + 1), float(r + 1),
                )
                if hit:
                    contacts.append((r, c, nx, ny, pen))

        return contacts
