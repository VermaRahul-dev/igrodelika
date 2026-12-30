from __future__ import annotations

import math
from typing import Any

import numpy as np


class SurfaceSampler3D:
    """Vectorized 3D terrain/surface height and slope sampler for foliage and prop placement."""

    @staticmethod
    def sample_heights(
        world: Any,
        xs: np.ndarray,
        zs: np.ndarray,
        *,
        mode: str = 'surface',
        max_slope_deg: float = 48.0,
    ) -> tuple[np.ndarray, np.ndarray]:
        n = xs.shape[0]
        env = getattr(world, 'environment', None)
        col_sys = getattr(world, 'collision', None)
        ground_y = env.ground_y if env is not None else getattr(world, 'ground_y', None)
        static_cols = getattr(col_sys, 'static_colliders', ()) if col_sys is not None else ()
        mesh_cols = getattr(col_sys, 'static_mesh_colliders', ()) if col_sys is not None else ()

        base_y = float(ground_y) if ground_y is not None else 0.0
        ys = np.full(n, base_y, dtype=np.float32)
        nys = np.ones(n, dtype=np.float32)
        has_hit = np.full(n, ground_y is not None, dtype=bool)

        if n == 0:
            return ys, has_hit

        min_x_pts = float(np.min(xs))
        max_x_pts = float(np.max(xs))
        min_z_pts = float(np.min(zs))
        max_z_pts = float(np.max(zs))

        for bx0, by0, bz0, bx1, by1, bz1 in static_cols:
            if bx1 < min_x_pts or bx0 > max_x_pts or bz1 < min_z_pts or bz0 > max_z_pts:
                continue
            in_box = (xs >= bx0) & (xs <= bx1) & (zs >= bz0) & (zs <= bz1)
            higher = in_box & ((~has_hit) | (by1 > ys))
            if np.any(higher):
                ys[higher] = float(by1)
                nys[higher] = 1.0
                has_hit[higher] = True

        for col, tf in mesh_cols:
            tris = getattr(col, 'triangles', None)
            if tris is None or len(tris) == 0:
                continue

            tris_arr = np.asarray(tris, dtype=np.float32)
            rad = math.radians(float(tf.ry))
            cos_y, sin_y = math.cos(rad), math.sin(rad)
            sx, sy, sz = float(tf.sx), float(tf.sy), float(tf.sz)
            px, py, pz = float(tf.tx), float(tf.ty), float(tf.tz)

            lx = tris_arr[:, :, 0] * sx
            ly = tris_arr[:, :, 1] * sy
            lz = tris_arr[:, :, 2] * sz

            wx = lx * cos_y + lz * sin_y + px
            wy = ly + py
            wz = -lx * sin_y + lz * cos_y + pz

            if (
                np.max(wx) < min_x_pts
                or np.min(wx) > max_x_pts
                or np.max(wz) < min_z_pts
                or np.min(wz) > max_z_pts
            ):
                continue

            min_tx = np.min(wx, axis=1)
            max_tx = np.max(wx, axis=1)
            min_tz = np.min(wz, axis=1)
            max_tz = np.max(wz, axis=1)

            for i in range(tris_arr.shape[0]):
                cand = (xs >= min_tx[i]) & (xs <= max_tx[i]) & (zs >= min_tz[i]) & (zs <= max_tz[i])
                if not np.any(cand):
                    continue

                x0, x1, x2 = float(wx[i, 0]), float(wx[i, 1]), float(wx[i, 2])
                y0, y1, y2 = float(wy[i, 0]), float(wy[i, 1]), float(wy[i, 2])
                z0, z1, z2 = float(wz[i, 0]), float(wz[i, 1]), float(wz[i, 2])

                e1x, e1y, e1z = x1 - x0, y1 - y0, z1 - z0
                e2x, e2y, e2z = x2 - x0, y2 - y0, z2 - z0
                nx = e1y * e2z - e1z * e2y
                ny = e1z * e2x - e1x * e2z
                nz = e1x * e2y - e1y * e2x
                n_len = math.sqrt(nx * nx + ny * ny + nz * nz)
                if n_len < 1e-6:
                    continue
                ny_norm = abs(ny) / n_len

                denom = (z1 - z2) * (x0 - x2) + (x2 - x1) * (z0 - z2)
                if abs(denom) < 1e-7:
                    continue

                cx = xs[cand]
                cz = zs[cand]
                w0 = ((z1 - z2) * (cx - x2) + (x2 - x1) * (cz - z2)) / denom
                w1 = ((z2 - z0) * (cx - x2) + (x0 - x2) * (cz - z2)) / denom
                w2 = 1.0 - w0 - w1

                inside = (w0 >= -1e-4) & (w1 >= -1e-4) & (w2 >= -1e-4)
                if not np.any(inside):
                    continue

                hit_y = w0[inside] * y0 + w1[inside] * y1 + w2[inside] * y2
                cand_indices = np.flatnonzero(cand)[inside]

                better = (~has_hit[cand_indices]) | (hit_y > ys[cand_indices])
                upd = cand_indices[better]
                ys[upd] = hit_y[better]
                nys[upd] = ny_norm
                has_hit[upd] = True

        min_ny = math.cos(math.radians(float(max_slope_deg)))
        valid = has_hit & (nys >= min_ny)

        if mode.strip().lower() == 'top':
            valid &= ys > (base_y + 0.05)

        return ys, valid
