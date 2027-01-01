from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from ..world import World


class CameraBuilder:
    """Builds and attaches Camera2D or Camera3D based on world mode."""

    @classmethod
    def build(cls, world: World, cfg: dict[str, Any]) -> None:
        cam_cfg = cfg.get('camera')
        if not isinstance(cam_cfg, dict):
            return

        if world.environment.mode == '3d':
            cls._build_3d(world, cam_cfg)
        else:
            cls._build_2d(world, cam_cfg)

    @classmethod
    def _build_3d(cls, world: World, cam_cfg: dict[str, Any]) -> None:
        from game_kit.worlds.world3d.camera3d import Camera3D

        cam = Camera3D(mode=str(cam_cfg.get('mode', 'free')))
        pos = cam_cfg.get('position') or cam_cfg.get('pos') or (0.0, 1.6, 4.0)
        cam.position = (float(pos[0]), float(pos[1]), float(pos[2]))
        cam.yaw = float(cam_cfg.get('yaw', 0.0))
        cam.pitch = float(cam_cfg.get('pitch', 0.0))
        if 'distance' in cam_cfg:
            cam.distance = float(cam_cfg['distance'])
        if 'shoulder_offset' in cam_cfg:
            cam.shoulder_offset = float(cam_cfg['shoulder_offset'])

        target_ref = cam_cfg.get('target')
        if isinstance(target_ref, str):
            target_ent = world.entities.get(target_ref)
            if target_ent is not None:
                cam.attach(target_ent, mode=cam_cfg.get('mode'), align_yaw=True)

        world.active_camera = cam

    @classmethod
    def _build_2d(cls, world: World, cam_cfg: dict[str, Any]) -> None:
        from game_kit.worlds.world2d.camera2d import Camera2D

        cam_kwargs = dict(cam_cfg)
        target_id = cam_kwargs.pop('target', None)
        sec_id = cam_kwargs.pop('secondary_target', None)
        cam = Camera2D(**cam_kwargs)

        if isinstance(target_id, str):
            target_ent = world.entities.get(target_id)
            if target_ent is not None:
                cam.attach(target_ent, snap=True)
        if isinstance(sec_id, str):
            cam.secondary_target = world.entities.get(sec_id)

        world.active_camera = cam
