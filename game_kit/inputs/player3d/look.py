# game_kit/inputs/player3d/look.py
from __future__ import annotations

from typing import Any

from input_kit.state import InputState


class Camera3DLookHelper:
    """Handles 3D mouse/pointer look rotation, FOV zoom, and camera target cycling."""

    def __init__(
        self,
        *,
        mouse_sensitivity: float = 0.25,
        fp_mouse_sensitivity: float = 0.05,
        mouse_look_fp: bool = True,
        invert_y: bool = False,
        invert_x: bool = False,
        default_fov: float = 65.0,
        aim_fov: float = 42.0,
    ) -> None:
        self.mouse_sensitivity: float = float(mouse_sensitivity)
        self.fp_mouse_sensitivity: float = float(fp_mouse_sensitivity)
        self.mouse_look_fp: bool = bool(mouse_look_fp)
        self.invert_y: bool = bool(invert_y)
        self.invert_x: bool = bool(invert_x)
        self.default_fov: float = float(default_fov)
        self.aim_fov: float = float(aim_fov)
        self.zoom_offset: float = 0.0

        self._look_ptr_id: int | None = None
        self._last_look_pos: tuple[float, float] | None = None
        self._pending_dx: float = 0.0
        self._pending_dy: float = 0.0

    def feed_mouse_delta(self, dx: float, dy: float) -> None:
        self._pending_dx += float(dx)
        self._pending_dy += float(dy)

    def clear(self) -> None:
        self._look_ptr_id = None
        self._last_look_pos = None
        self._pending_dx = 0.0
        self._pending_dy = 0.0

    def _consume_pending_delta(self) -> tuple[float, float]:
        dx, dy = self._pending_dx, self._pending_dy
        self._pending_dx = 0.0
        self._pending_dy = 0.0
        return dx, dy

    @staticmethod
    def watch(world: Any, target: Any, *, mode: str | None = None) -> None:
        cam = getattr(world, 'active_camera', None)
        if cam is None:
            return
        if target is None:
            cam.attach(None, mode='free', align_yaw=False)
        else:
            cam.attach(target, mode=mode, align_yaw=True)

    def update_look(
        self,
        state: InputState,
        cam: Any,
        actor: Any,
        *,
        preset: str,
    ) -> None:
        cam_mode = getattr(cam, 'mode', 'third_person')
        is_fp = cam_mode == 'first_person'
        is_free_look = is_fp or cam_mode == 'free' or preset == 'spectator'

        sx = -1.0 if self.invert_x else 1.0
        sy = -1.0 if self.invert_y else 1.0

        if preset != 'locked' and is_free_look and self.mouse_look_fp:
            dx, dy = self._consume_pending_delta()
            if dx != 0.0 or dy != 0.0:
                cam.rotate(dx * self.fp_mouse_sensitivity * sx, dy * self.fp_mouse_sensitivity * sy)
            self._look_ptr_id = None
            self._last_look_pos = None
        elif preset != 'locked':
            self._pending_dx = 0.0
            self._pending_dy = 0.0
            if self._look_ptr_id is None:
                for ptr in state.pointers.values():
                    if ptr.active and ptr.button == 0:
                        self._look_ptr_id = ptr.id
                        self._last_look_pos = (ptr.x, ptr.y)
                        break
            else:
                ptr = state.pointers.get(self._look_ptr_id)
                if ptr is None or not ptr.active or ptr.just_released:
                    self._look_ptr_id = None
                    self._last_look_pos = None
                elif self._last_look_pos is not None:
                    dx = ptr.x - self._last_look_pos[0]
                    dy = ptr.y - self._last_look_pos[1]
                    if dx != 0.0 or dy != 0.0:
                        cam.rotate(dx * self.mouse_sensitivity * sx, dy * self.mouse_sensitivity * sy)
                    self._last_look_pos = (ptr.x, ptr.y)
        else:
            self._pending_dx = 0.0
            self._pending_dy = 0.0

        if is_fp and actor is not None and not actor.destroyed:
            actor.transform.ry = (180.0 - float(getattr(cam, 'yaw', 0.0))) % 360.0

    def update_zoom(self, dt: float, cam: Any, *, zoom_in: bool, zoom_out: bool, aim_mode: bool) -> None:
        if zoom_in:
            self.zoom_offset = max(-35.0, self.zoom_offset - 35.0 * dt)
        if zoom_out:
            self.zoom_offset = min(25.0, self.zoom_offset + 35.0 * dt)
        base_fov = self.aim_fov if aim_mode else self.default_fov
        if hasattr(cam, 'fov'):
            cam.fov = max(15.0, min(110.0, base_fov + self.zoom_offset))
