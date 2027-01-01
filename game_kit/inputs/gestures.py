from __future__ import annotations

from typing import Any

from input_kit.state import InputState


class SwipeDetector:
    """Detects 4-way swipe gestures from `InputState.pointers` with axis hysteresis."""

    def __init__(
        self,
        *,
        threshold_px: float = 28.0,
        axis_bias: float = 1.25,
        continuous: bool = False,
    ) -> None:
        self.threshold_px: float = float(threshold_px)
        self.axis_bias: float = float(axis_bias)
        self.continuous: bool = bool(continuous)

        self._ptr_id: int | None = None
        self._start_pos: tuple[float, float] | None = None
        self._triggered: bool = False

    def reset(self) -> None:
        self._ptr_id = None
        self._start_pos = None
        self._triggered = False

    def update(self, state: InputState) -> tuple[int, int] | None:
        """Return `(dr, dc)` in grid coordinates (up=(-1,0), down=(1,0), left=(0,-1), right=(0,1)) or None."""
        if self._ptr_id is None:
            for ptr in state.pointers.values():
                if ptr.active and ptr.just_pressed and ptr.button == 0:
                    self._ptr_id = ptr.id
                    self._start_pos = (float(ptr.x), float(ptr.y))
                    self._triggered = False
                    break
            return None

        ptr = state.pointers.get(self._ptr_id)
        if ptr is None or not ptr.active or ptr.just_released:
            res = self._evaluate(ptr) if (ptr is not None and not self._triggered and self._start_pos is not None) else None
            self.reset()
            return res

        if self._triggered and not self.continuous:
            return None

        res = self._evaluate(ptr)
        if res is not None:
            if self.continuous:
                self._start_pos = (float(ptr.x), float(ptr.y))
            else:
                self._triggered = True
        return res

    def _evaluate(self, ptr: Any) -> tuple[int, int] | None:
        if self._start_pos is None:
            return None
        dx = float(ptr.x) - self._start_pos[0]
        dy = float(ptr.y) - self._start_pos[1]
        adx, ady = abs(dx), abs(dy)

        if max(adx, ady) < self.threshold_px:
            return None

        if adx >= ady * self.axis_bias:
            return (0, 1) if dx > 0.0 else (0, -1)
        if ady >= adx * self.axis_bias:
            # В InputState ось Y направлена вниз: dy < 0 — вверх (dr = -1)
            return (-1, 0) if dy < 0.0 else (1, 0)
        return None


class PointerHelper:
    """Translates pointer screen positions into world coordinates and TileMap `(row, col)` cells."""

    @staticmethod
    def get_just_pressed(state: InputState, button: int | None = None) -> Any:
        for ptr in state.pointers.values():
            if ptr.active and ptr.just_pressed and (button is None or ptr.button == button):
                return ptr
        return None

    @staticmethod
    def screen_to_world(world: Any, sx: float, sy: float, view: Any = None) -> tuple[float, float]:
        if view is not None and hasattr(view, 'screen_to_world'):
            return view.screen_to_world(sx, sy)
        cam = getattr(world, 'active_camera', None)
        if cam is not None and hasattr(cam, 'screen_to_world'):
            return cam.screen_to_world(sx, sy)
        return (float(sx), float(sy))

    @classmethod
    def screen_to_cell(cls, world: Any, sx: float, sy: float, view: Any = None) -> tuple[int, int] | None:
        if view is not None and hasattr(view, 'screen_to_cell'):
            return view.screen_to_cell(sx, sy)

        tmap = getattr(world, 'active_map', None)
        if tmap is None:
            return None

        wx, wy = cls.screen_to_world(world, sx, sy, view=view)
        ts = float(getattr(tmap, 'tile_size', 1.0)) or 1.0
        col = int(wx // ts)
        row = int(tmap.rows - 1 - (wy // ts)) if getattr(tmap, 'y_down', True) else int(wy // ts)
        if 0 <= row < tmap.rows and 0 <= col < tmap.cols:
            return (row, col)
        return None
