from __future__ import annotations

from typing import Any

from input_kit.state import InputState

from ..gestures import PointerHelper


class RtsSelectionHelper:
    """Handles Warcraft-style RTS unit selection, drag-box, control groups, and right-click commands."""

    def __init__(self, *, player_team_id: int = 0) -> None:
        self.player_team_id: int = int(player_team_id)
        self.selected_entities: list[Any] = []
        self.control_groups: dict[int, list[Any]] = {}
        self.selection_box: tuple[float, float, float, float] | None = None

        self._drag_ptr_id: int | None = None
        self._drag_start_world: tuple[float, float] | None = None

    def reset(self) -> None:
        self._drag_ptr_id = None
        self._drag_start_world = None
        self.selection_box = None

    def prune_destroyed(self) -> None:
        self.selected_entities = [e for e in self.selected_entities if not getattr(e, 'destroyed', False)]

    def handle_control_groups(self, world: Any, state: InputState, *, ctrl_down: bool) -> None:
        cam = getattr(world, 'active_camera', None)
        for grp_idx in range(1, 10):
            if not state.is_key_just_pressed(str(grp_idx)):
                continue
            if ctrl_down:
                if self.selected_entities:
                    self.control_groups[grp_idx] = list(self.selected_entities)
            else:
                grp = [e for e in self.control_groups.get(grp_idx, ()) if not getattr(e, 'destroyed', False)]
                self.control_groups[grp_idx] = grp
                if grp:
                    self.selected_entities = list(grp)
                    if cam is not None and hasattr(cam, 'focus_on'):
                        cam.focus_on(grp)

    def issue_stop(self, world: Any, on_rts_command: Any = None) -> None:
        if not self.selected_entities:
            return
        for ent in self.selected_entities:
            nav = getattr(ent, 'navigator', None)
            if nav is not None and hasattr(nav, 'clear_goal'):
                nav.clear_goal()
        if callable(on_rts_command):
            on_rts_command(world, list(self.selected_entities), 'stop', None, None)

    def update_selection(
        self,
        world: Any,
        state: InputState,
        *,
        view: Any = None,
        additive: bool = False,
    ) -> None:
        if self._drag_ptr_id is None:
            lmb = PointerHelper.get_just_pressed(state, button=0)
            if lmb is not None:
                self._drag_ptr_id = lmb.id
                self._drag_start_world = PointerHelper.screen_to_world(world, lmb.x, lmb.y, view=view)
            return

        ptr = state.pointers.get(self._drag_ptr_id)
        if ptr is None or not ptr.active or ptr.just_released:
            if self._drag_start_world is not None and ptr is not None:
                end_world = PointerHelper.screen_to_world(world, ptr.x, ptr.y, view=view)
                self._finish_selection(world, self._drag_start_world, end_world, additive=additive)
            self.reset()
        elif self._drag_start_world is not None:
            cur_world = PointerHelper.screen_to_world(world, ptr.x, ptr.y, view=view)
            x0, y0 = self._drag_start_world
            x1, y1 = cur_world
            self.selection_box = (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))

    def handle_right_click(
        self,
        world: Any,
        state: InputState,
        *,
        view: Any = None,
        on_rts_command: Any = None,
    ) -> None:
        rmb = PointerHelper.get_just_pressed(state, button=2)
        if rmb is None or not self.selected_entities:
            return

        cell = PointerHelper.screen_to_cell(world, rmb.x, rmb.y, view=view)
        wx, wy = PointerHelper.screen_to_world(world, rmb.x, rmb.y, view=view)
        target_ent = self.pick_entity_at(world, wx, wy, cell=cell)

        is_enemy = (
            target_ent is not None
            and getattr(target_ent.info, 'team_id', self.player_team_id) != self.player_team_id
        )
        cmd = 'attack' if is_enemy else 'move'

        if callable(on_rts_command):
            on_rts_command(world, list(self.selected_entities), cmd, cell, target_ent)
        elif cell is not None:
            row, col = cell
            for ent in self.selected_entities:
                nav = getattr(ent, 'navigator', None)
                if nav is not None and hasattr(nav, 'set_goal'):
                    nav.set_goal(row, col)

    def _finish_selection(
        self,
        world: Any,
        start_w: tuple[float, float],
        end_w: tuple[float, float],
        *,
        additive: bool = False,
    ) -> None:
        x0, y0 = min(start_w[0], end_w[0]), min(start_w[1], end_w[1])
        x1, y1 = max(start_w[0], end_w[0]), max(start_w[1], end_w[1])
        is_box = (x1 - x0) > 6.0 or (y1 - y0) > 6.0

        picked: list[Any] = []
        if is_box:
            for ent in getattr(world, 'entities', ()):
                if getattr(ent, 'destroyed', False):
                    continue
                info = getattr(ent, 'info', None)
                if info is None or getattr(info, 'team_id', -1) != self.player_team_id:
                    continue
                if info.selectable is False or info.group_selectable is False:
                    continue
                ex = float(ent.transform.tx)
                ey = float(ent.transform.ty)
                if not (ex < x0 or ex > x1 or ey < y0 or ey > y1):
                    picked.append(ent)
        else:
            single = self.pick_entity_at(world, end_w[0], end_w[1])
            if single is not None and getattr(single.info, 'selectable', True) is not False:
                picked.append(single)

        if additive:
            for ent in picked:
                if ent not in self.selected_entities:
                    self.selected_entities.append(ent)
        elif picked:
            self.selected_entities = picked

    @staticmethod
    def pick_entity_at(world: Any, wx: float, wy: float, cell: tuple[int, int] | None = None):
        tmap = getattr(world, 'active_map', None)
        ts = float(getattr(tmap, 'tile_size', 32.0)) or 32.0
        best_ent = None
        best_d2 = (ts * 0.65) ** 2

        for ent in getattr(world, 'entities', ()):
            if getattr(ent, 'destroyed', False):
                continue
            grid = getattr(ent, 'grid', None)
            if cell is not None and grid is not None:
                if int(round(grid.row)) == cell[0] and int(round(grid.col)) == cell[1]:
                    return ent
            dx = float(ent.transform.tx) - wx
            dy = float(ent.transform.ty) - wy
            d2 = dx * dx + dy * dy
            if not (d2 > best_d2):
                best_d2 = d2
                best_ent = ent
        return best_ent
