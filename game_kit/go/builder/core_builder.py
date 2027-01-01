from __future__ import annotations

from typing import Any

from math_kit import Transform

from ..components.facing import FacingController
from ..components.info import ObjectInfo
from .utils import parse_scale, parse_vec3


class CoreBuilder:
    """Builds core GameObject identity, transform, facing controller, and attached camera."""

    @staticmethod
    def build_info(cfg: dict[str, Any]) -> ObjectInfo:
        team = cfg.get('team')
        team_id = int(cfg.get('team_id', 1 if team == 'enemy' else 0))
        raw_id = cfg.get('entity_id') or cfg.get('id')
        kwargs: dict[str, Any] = {
            'name': str(cfg.get('name') or raw_id or ''),
            'kind': str(cfg.get('kind') or cfg.get('type') or 'entity'),
            'entity_type': str(cfg.get('entity_type') or 'unit'),
            'team': team,
            'team_id': team_id,
            'tags': set(cfg.get('tags') or ()),
            'immune_tags': set(cfg.get('immune_tags') or ()),
            'z_layer': cfg.get('z_layer'),
            'selectable': cfg.get('selectable'),
            'group_selectable': cfg.get('group_selectable'),
        }
        if raw_id is not None:
            kwargs['entity_id'] = str(raw_id)
        return ObjectInfo(**kwargs)

    @staticmethod
    def build_transform(cfg: dict[str, Any], *, is_3d: bool) -> Transform:
        raw_pos = cfg.get('position') or cfg.get('pos')
        if isinstance(raw_pos, (list, tuple)) and len(raw_pos) >= 2:
            x, y, z = parse_vec3(raw_pos)
        else:
            x = float(cfg.get('x', 0.0))
            y = float(cfg.get('y', 0.0))
            z = float(cfg.get('z', 0.0))

        rx = float(cfg.get('rx', 0.0))
        ry = float(cfg.get('ry', cfg.get('angle', 0.0) if is_3d else 0.0))
        rz = float(cfg.get('rz', 0.0 if is_3d else cfg.get('angle', 0.0)))
        sx, sy, sz = parse_scale(cfg.get('scale'), cfg)

        return Transform(x=x, y=y, z=z, rx=rx, ry=ry, rz=rz, sx=sx, sy=sy, sz=sz)

    @staticmethod
    def build_facing(cfg: dict[str, Any]) -> FacingController | None:
        mode = cfg.get('facing_mode')
        if mode and str(mode).strip().lower() != 'none':
            offset = cfg.get('facing_offset', cfg.get('angle_offset', 0.0))
            return FacingController(mode=str(mode).strip().lower(), angle_offset=float(offset))
        return None

    @staticmethod
    def build_camera(cfg: dict[str, Any], *, is_3d: bool) -> Any:
        cam_cfg = cfg.get('camera')
        if not isinstance(cam_cfg, dict):
            return None
        if is_3d:
            from game_kit.worlds.world3d.camera3d import Camera3D

            return Camera3D(**cam_cfg)
        from game_kit.worlds.world2d.camera2d import Camera2D

        return Camera2D(**cam_cfg)
