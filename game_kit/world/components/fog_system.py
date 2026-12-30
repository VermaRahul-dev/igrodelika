from __future__ import annotations

from typing import Any

from game_kit.world.protocols import FogUpdatedEvent

class FogSystem:
    """Computes per-team Fog of War for active TileMaps with trigger-zone vision modifiers."""

    def __init__(self) -> None:
        self.last_diffs: dict[int | str, set[tuple[int, int]]] = {}
        self._last_signatures: dict[int | str, tuple[Any, ...]] = {}

    def clear(self) -> None:
        self.last_diffs.clear()
        self._last_signatures.clear()

    def update(self, world: Any) -> None:
        tmap = getattr(world, 'active_map', None)
        if tmap is None or not getattr(tmap, 'fog_enabled', False):
            return

        sources_by_team: dict[int | str, list[tuple[int, int, int]]] = {
            tid: [] for tid in tmap.fog_layers.keys()
        }
        sig_by_team: dict[int | str, list[tuple[str, int, int, int]]] = {
            tid: [] for tid in tmap.fog_layers.keys()
        }

        triggers = getattr(world, 'triggers', None)
        for entity in world.entities:
            if entity.destroyed or entity.grid is None:
                continue
            base_radius = entity.grid.vision_radius
            if base_radius <= 0:
                continue

            vis_mult = 1.0
            if triggers is not None:
                mods = triggers.get_modifiers(entity.info.entity_id)
                vis_mult = float(mods.get('vision_multiplier', 1.0))  # type: ignore[arg-type]

            eff_radius = max(1, int(round(base_radius * vis_mult)))
            team_key = entity.info.team_id or entity.info.team or 0
            if not team_key or team_key == 'neutral':
                continue

            r, c = entity.grid.cell
            sources_by_team.setdefault(team_key, []).append((r, c, eff_radius))
            sig_by_team.setdefault(team_key, []).append((entity.info.entity_id, r, c, eff_radius))

        next_sigs: dict[int | str, tuple[Any, ...]] = {}
        diffs: dict[int | str, set[tuple[int, int]]] = {}

        for team_key, sources in sources_by_team.items():
            cur_sig = tuple(sorted(sig_by_team.get(team_key, [])))
            next_sigs[team_key] = cur_sig
            if self._last_signatures.get(team_key) == cur_sig:
                continue
            changed, _ = tmap.update_fog(sources, team=team_key)
            diffs[team_key] = changed
            if changed:
                world.emit_event(FogUpdatedEvent(team=team_key))

        self._last_signatures = next_sigs
        self.last_diffs = diffs

__all__ = [
    'FogSystem',
]
