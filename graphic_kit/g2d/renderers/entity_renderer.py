from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any

from graphic_kit.g2d.graphic2d import Graphic2D, GroupHandle
from graphic_kit.g2d.renderers.visual_compiler import CanvasLayerPlayer, compile_visual_stack

def _freeze_sig(sig: Any) -> Any:
    """Create a copied snapshot of a visual signature for change detection."""
    if isinstance(sig, dict):
        return {k: _freeze_sig(v) for k, v in sig.items()}
    if isinstance(sig, list):
        return [_freeze_sig(v) for v in sig]
    return sig

@dataclass(slots=True)
class _EntityVisualRecord:
    """Internal visual playback & cache record owned by EntityRenderer."""

    base_sig: Any = None
    base_stack: list[CanvasLayerPlayer] = field(default_factory=list)
    slot_sigs: dict[str, Any] = field(default_factory=dict)
    slot_stacks: dict[str, list[CanvasLayerPlayer]] = field(default_factory=dict)
    dirty: bool = True

    def iter_all_players(self) -> Iterable[CanvasLayerPlayer]:
        yield from self.base_stack
        for stack in self.slot_stacks.values():
            yield from stack

class EntityRenderer:
    """Smart entity renderer managing visual stacks, slots, animations, and dirty state externally."""

    def __init__(self, *, preferred_size: int = 40) -> None:
        self._preferred_size = max(8, int(preferred_size))
        self._records: dict[Any, _EntityVisualRecord] = {}
        self.selection_ring_color: tuple[float, float, float, float] = (0.25, 0.85, 0.35, 0.85)

    @property
    def preferred_size(self) -> int:
        return self._preferred_size

    @preferred_size.setter
    def preferred_size(self, value: int) -> None:
        sz = max(8, int(value))
        if sz != self._preferred_size:
            self._preferred_size = sz
            self.clear()

    def clear(self) -> None:
        self._records.clear()

    def remove(self, entity_id: Any) -> bool:
        return self._records.pop(entity_id, None) is not None

    def mark_dirty(self, entity_id: Any) -> None:
        rec = self._records.get(entity_id)
        if rec is not None:
            rec.dirty = True

    def _sync_record(self, entity: Any) -> _EntityVisualRecord:
        eid = entity.info.entity_id
        rec = self._records.get(eid)
        if rec is None:
            rec = _EntityVisualRecord()
            self._records[eid] = rec

        vis = entity.visual2d
        if vis is None:
            return rec

        auto_play = vis.playing
        cur_sig = vis.current_visual
        if rec.base_sig != cur_sig:
            rec.base_stack = compile_visual_stack(
                cur_sig,
                preferred_size=self._preferred_size,
                auto_play=auto_play,
            )
            rec.base_sig = _freeze_sig(cur_sig)
            rec.dirty = True

        raw_slots = vis.slots
        if raw_slots:
            active_keys = set(raw_slots.keys())
            for stale_key in list(rec.slot_stacks.keys()):
                if stale_key not in active_keys:
                    rec.slot_stacks.pop(stale_key, None)
                    rec.slot_sigs.pop(stale_key, None)
                    rec.dirty = True

            for slot_name, slot_spec in raw_slots.items():
                slot_vis = getattr(slot_spec, 'current_visual', slot_spec)
                if rec.slot_sigs.get(slot_name) != slot_vis:
                    rec.slot_stacks[slot_name] = compile_visual_stack(
                        slot_vis,
                        preferred_size=self._preferred_size,
                        auto_play=auto_play,
                    )
                    rec.slot_sigs[slot_name] = _freeze_sig(slot_vis)
                    rec.dirty = True
        elif rec.slot_stacks:
            rec.slot_stacks.clear()
            rec.slot_sigs.clear()
            rec.dirty = True

        return rec

    def step(
        self,
        dt: float,
        entities: Iterable[Any] | None,
        *,
        on_auto_remove: Callable[[Any], None] | None = None,
    ) -> bool:
        """Advance entity animations and detect visual changes. Returns True if redraw is needed."""
        if entities is None:
            if self._records:
                self._records.clear()
                return True
            return False

        any_changed = False
        seen_ids: set[Any] = set()

        for entity in list(entities):
            eid = entity.info.entity_id
            if entity.destroyed:
                if self._records.pop(eid, None) is not None:
                    any_changed = True
                continue

            seen_ids.add(eid)
            if entity._dirty_mask:
                any_changed = True

            had_record = eid in self._records
            rec = self._sync_record(entity)
            if not had_record or rec.dirty:
                any_changed = True

            vis = entity.visual2d
            if vis is None or not vis.playing:
                continue

            players = list(rec.iter_all_players())
            if not players:
                continue

            all_finished = True
            for player in players:
                if player.is_animated:
                    changed, _ = player.step(dt)
                    if changed:
                        rec.dirty = True
                        any_changed = True
                    if player.playing:
                        all_finished = False
                else:
                    all_finished = False

            if all_finished and entity.auto_remove:
                if callable(on_auto_remove):
                    on_auto_remove(entity)
                else:
                    entity.destroyed = True
                self._records.pop(eid, None)
                any_changed = True

        stale_ids = [eid for eid in self._records if eid not in seen_ids]
        for eid in stale_ids:
            self._records.pop(eid, None)
            any_changed = True

        return any_changed
    @staticmethod
    def draw_player_stack(
        g2d: Graphic2D,
        group: GroupHandle,
        stack: list[CanvasLayerPlayer],
        px: float,
        py: float,
        w: float,
        h: float,
        *,
        tint: tuple[float, float, float, float] = (1.0, 1.0, 1.0, 1.0),
        flip_x: bool = False,
        flip_y: bool = False,
        angle: float = 0.0,
    ) -> None:
        """Draw a compiled ``CanvasLayerPlayer`` stack onto ``Graphic2D``."""
        tr, tg, tb, ta = tint
        has_rot = abs(angle) > 1e-4
        if has_rot:
            g2d.push_transform(group)
            g2d.rotate(group, angle, (px + w * 0.5, py + h * 0.5))

        for player in stack:
            if not player.visible:
                continue
            tex = player.current_texture()
            if not player.is_solid_color and tex is None:
                continue

            sw = w * player.scale
            sh = h * player.scale
            ox, oy = player.offset
            rx = px + (w - sw) * 0.5 + ox
            ry = py + (h - sh) * 0.5 + oy

            pr, pg, pb, pa = player.base_rgba
            g2d.set_color(group, (pr * tr, pg * tg, pb * tb, pa * ta))

            tc: tuple[float, ...] | None = None
            if tex is not None:
                if player.is_uv_animated:
                    tc = player.current_tex_coords(tex)
                elif flip_x or flip_y:
                    base = getattr(tex, 'tex_coords', None)
                    tc = tuple(base) if base is not None else (0.0, 0.0, 1.0, 0.0, 1.0, 1.0, 0.0, 1.0)

                if tc is not None and len(tc) == 8:
                    if flip_x:
                        tc = (tc[2], tc[3], tc[0], tc[1], tc[6], tc[7], tc[4], tc[5])
                    if flip_y:
                        tc = (tc[6], tc[7], tc[4], tc[5], tc[2], tc[3], tc[0], tc[1])

            g2d.draw_rect(group, rx, ry, sw, sh, texture=tex, tex_coords=tc)

        if has_rot:
            g2d.pop_transform(group)

    def render(
        self,
        g2d: Graphic2D,
        group: GroupHandle,
        entities: list[Any],
        *,
        cell_size: float,
        step_px: float,
        projection: str,
        world_to_canvas_px: Callable[[float, float, int], tuple[float, float]],
        get_elevation: Callable[[int, int], int] | None = None,
        fog_enabled: bool = False,
        viewer_team: Any = None,
        get_fog: Callable[[int, int], int] | None = None,
        fog_unexplored_val: int = 0,
        fog_visible_val: int = 2,
        selected_ids: Iterable[Any] = (),
    ) -> None:
        if not entities:
            return

        csize = float(cell_size)
        selected_set = selected_ids if isinstance(selected_ids, (set, frozenset)) else set(selected_ids)

        sorted_entities = sorted(
            entities,
            key=lambda e: (
                e.info.z_layer,
                (e.grid.row + (e.grid.footprint[0] - 1) * 0.5) if e.grid is not None else e.transform.ty,
            ),
        )

        for entity in sorted_entities:
            vis = entity.visual2d
            if vis is None or not vis.visible or entity.destroyed:
                continue

            if entity.grid is not None:
                row, col = entity.grid.row, entity.grid.col
                er, ec = entity.grid.cell
                fp_r, fp_c = entity.grid.footprint
                submerged = entity.grid.submerged
                visible_in_fog = bool(entity.props.get('visible_in_fog', False))
            else:
                row, col = entity.transform.ty, entity.transform.tx
                er, ec = int(round(row)), int(round(col))
                fp_r, fp_c = 1, 1
                submerged = False
                visible_in_fog = False

            is_own = entity.info.team_id == viewer_team

            if viewer_team is not None and fog_enabled and not is_own and callable(get_fog):
                fog_val = get_fog(er, ec)
                if fog_val == fog_unexplored_val:
                    continue
                if fog_val != fog_visible_val and not visible_in_fog:
                    continue

            if submerged and not is_own:
                continue

            elev = get_elevation(er, ec) if callable(get_elevation) else 0
            px, py = world_to_canvas_px(row, col, elev)

            if projection == 'ortho' and fp_r > 1:
                py -= (fp_r - 1) * step_px

            ew = csize * fp_c * entity.transform.sx
            eh = csize * fp_r * entity.transform.sy
            ex = px + (csize * fp_c - ew) * 0.5
            ey = py + (csize * fp_r - eh) * 0.5

            eid = entity.info.entity_id
            if eid in selected_set:
                g2d.set_color(group, self.selection_ring_color)
                g2d.draw_rect(group, ex, ey, ew, eh)

            rec = self._sync_record(entity)
            tr, tg, tb, ta = vis.tint_color
            if submerged:
                tint = (tr * 0.55, tg * 0.75, tb * 1.0, ta * 0.65)
            else:
                tint = (tr, tg, tb, ta)

            angle = entity.transform.rz
            flip_x = vis.flip_x
            flip_y = vis.flip_y

            if abs(angle) > 1e-3:
                g2d.push_transform(group)
                g2d.rotate(group, angle, (ex + ew * 0.5, ey + eh * 0.5))
                self.draw_player_stack(
                    g2d, group, rec.base_stack, ex, ey, ew, eh,
                    tint=tint, flip_x=flip_x, flip_y=flip_y,
                )
                for slot_stack in rec.slot_stacks.values():
                    self.draw_player_stack(
                        g2d, group, slot_stack, ex, ey, ew, eh,
                        tint=tint, flip_x=flip_x, flip_y=flip_y,
                    )
                g2d.pop_transform(group)
            else:
                self.draw_player_stack(
                    g2d, group, rec.base_stack, ex, ey, ew, eh,
                    tint=tint, flip_x=flip_x, flip_y=flip_y,
                )
                for slot_stack in rec.slot_stacks.values():
                    self.draw_player_stack(
                        g2d, group, slot_stack, ex, ey, ew, eh,
                        tint=tint, flip_x=flip_x, flip_y=flip_y,
                    )

            rec.dirty = False
            entity._dirty_mask = 0
