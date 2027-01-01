from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np

from app_games.pacman.model.pacman_core import PacmanCore
from game_kit.go.game_object import GameObject
from game_kit.world.protocols import WorldCommand, WorldEvent
from game_kit.world.world import World
from game_kit.world.builder.world_builder import WorldBuilder

TILE_FLOOR = 0
TILE_WALL = 1

ICON_EMPTY = 0
ICON_DOT = 1
ICON_ENERGIZER = 2


# ------------------------------------------------------------------ #
#  Commands (ViewModel / AI -> World)
# ------------------------------------------------------------------ #


@dataclass(frozen=True, slots=True)
class SetDirectionCommand(WorldCommand):
    """Queue a movement direction change for Pac-Man."""

    direction: str = ''


@dataclass(frozen=True, slots=True)
class GhostMoveCommand(WorldCommand):
    """Move a specific ghost one tile step as decided by its AI script."""

    ghost_idx: int = -1
    direction: str = ''


@dataclass(frozen=True, slots=True)
class RestartPacmanCommand(WorldCommand):
    """Reset the current Pac-Man level without rebuilding the maze map."""


# ------------------------------------------------------------------ #
#  Events (World -> ViewModel)
# ------------------------------------------------------------------ #


@dataclass(frozen=True, slots=True)
class PacmanStateChangedEvent(WorldEvent):
    """Emitted whenever score, lives, fright timer, or step outcome changes."""

    score: int = 0
    lives: int = 0
    fright_ticks: int = 0
    step_event: str = ''


@dataclass(frozen=True, slots=True)
class PacmanGameOverEvent(WorldEvent):
    """Emitted when all dots are eaten or all lives are lost."""

    won: bool = False
    score: int = 0


# ------------------------------------------------------------------ #
#  Pac-Man Simulation World
# ------------------------------------------------------------------ #


class PacmanWorld(World):
    """Headless Pac-Man simulation world driven by declarative ``.world`` levels and AI."""

    STEP_INTERVAL: float = 0.20

    def __init__(self) -> None:
        super().__init__(mode='tile', team_count=2, selection_enabled=False)
        self.core = PacmanCore()
        self._step_accum: float = 0.0
        self.pacman_obj: GameObject | None = None
        self.ghost_objs: list[GameObject] = []

    @property
    def map(self) -> Any:
        tmap = self.active_map
        if tmap is None:
            raise RuntimeError('Active TileMap is not built yet.')
        return tmap

    def probe_ghost_move(self, ghost_idx: int, direction: str) -> tuple[bool, tuple[int, int]]:
        return self.core.probe_ghost_move(ghost_idx, direction)

    def on_spawned(self) -> None:
        """Bind ``PacmanCore`` to map grids and spawned entities after build or respawn."""
        self.pacman_obj = None
        self.ghost_objs.clear()

        if not self.maps:
            return

        self._step_accum = 0.0
        keep_progress = bool(self.metadata.get('keep_progress', False))
        self._bind_level_from_map(keep_progress=keep_progress)
        self._sync_board_and_actors()

        self.emit_event(
            PacmanStateChangedEvent(
                score=self.core.score,
                lives=self.core.lives,
                fright_ticks=0,
                step_event='reset',
            )
        )

    def _bind_level_from_map(self, *, keep_progress: bool = False) -> None:
        """Read walls, dots, energizers, and actor spawns from active ``TileMap`` and entities."""
        board_arr = self.map.visual_layers['board'].data
        wall_r, wall_c = np.nonzero(board_arr == TILE_WALL)
        walls = {(int(r), int(c)) for r, c in zip(wall_r, wall_c)}

        icons_arr = self.map.visual_layers['icons'].data
        dot_r, dot_c = np.nonzero(icons_arr == ICON_DOT)
        dots = {(int(r), int(c)) for r, c in zip(dot_r, dot_c)}

        en_r, en_c = np.nonzero(icons_arr == ICON_ENERGIZER)
        energizers = {(int(r), int(c)) for r, c in zip(en_r, en_c)}

        ghost_entities: list[GameObject] = []
        for ent in self.entities:
            if ent.destroyed:
                continue
            if ent.info.kind == 'pacman' or ent.info.entity_id == 'pacman':
                self.pacman_obj = ent
            elif ent.info.kind == 'ghost' or ent.info.entity_id.startswith('ghost'):
                ghost_entities.append(ent)

        ghost_entities.sort(key=lambda e: e.info.entity_id)
        self.ghost_objs = ghost_entities

        player_spawn = (
            (int(round(self.pacman_obj.grid.row)), int(round(self.pacman_obj.grid.col)))
            if (self.pacman_obj is not None and self.pacman_obj.grid is not None)
            else (11, 7)
        )
        ghost_spawns: list[tuple[int, int, tuple[float, float, float, float]]] = []
        for idx, g in enumerate(self.ghost_objs):
            gr = int(round(g.grid.row)) if g.grid is not None else 7
            gc = int(round(g.grid.col)) if g.grid is not None else 7
            col = (
                tuple(g.visual2d.tint_color)
                if g.visual2d is not None
                else (0.95, 0.25, 0.25, 1.0)
            )
            g.props.update(ghost_idx=idx, direction='up', move_timer=self.STEP_INTERVAL)
            ghost_spawns.append((gr, gc, col))  # type: ignore[arg-type]

        self.core.load_level(
            rows=self.map.rows,
            cols=self.map.cols,
            walls=walls,
            dots=dots,
            energizers=energizers,
            player_spawn=player_spawn,
            ghost_spawns=ghost_spawns,
            keep_progress=keep_progress,
        )


    def handle_command(self, command: WorldCommand) -> None:
        """Process queued direction, AI ghost step, or restart commands."""
        if isinstance(command, SetDirectionCommand):
            self.core.set_direction(command.direction)
        elif isinstance(command, GhostMoveCommand):
            if not self.maps or self.core.game_over or self.core.won:
                return
            prev_player = self.core.player
            hit_ev = self.core.step_ghost(command.ghost_idx, command.direction)
            self._sync_board_and_actors()
            if hit_ev:
                if hit_ev in ('hit', 'over'):
                    self.spawn_entity('explosion', row=float(prev_player[0]), col=float(prev_player[1]))
                    for g_obj in self.ghost_objs:
                        g_obj.props['direction'] = 'up'
                self.emit_event(
                    PacmanStateChangedEvent(
                        score=self.core.score,
                        lives=self.core.lives,
                        fright_ticks=self.core.fright_ticks,
                        step_event=hit_ev,
                    )
                )
                if hit_ev == 'over':
                    self.emit_event(PacmanGameOverEvent(won=False, score=self.core.score))
        elif isinstance(command, RestartPacmanCommand):
            self.metadata['keep_progress'] = False
            WorldBuilder.reset_layers_and_entities(
                self,
                self.metadata,
                clear_layers=('icons',),
            )

    def update_world(self, dt: float) -> None:
        """Advance grid-based Pac-Man simulation."""
        if not self.maps or self.core.game_over or self.core.won:
            return

        self._step_accum += dt
        if not (self._step_accum >= self.STEP_INTERVAL):
            return
        self._step_accum %= self.STEP_INTERVAL

        prev_player = self.core.player
        step_ev = self.core.step()

        if step_ev in ('hit', 'over'):
            self.spawn_entity('explosion', row=float(prev_player[0]), col=float(prev_player[1]))
            for g_obj in self.ghost_objs:
                g_obj.props['direction'] = 'up'

        self._sync_board_and_actors()

        self.emit_event(
            PacmanStateChangedEvent(
                score=self.core.score,
                lives=self.core.lives,
                fright_ticks=self.core.fright_ticks,
                step_event=step_ev,
            )
        )

        if step_ev in ('win', 'over'):
            self.emit_event(
                PacmanGameOverEvent(
                    won=(step_ev == 'win'),
                    score=self.core.score,
                )
            )

    def _sync_board_and_actors(self) -> None:
        """Project dots/energizers onto ``icons`` layer and update actor transforms."""
        self.map.clear_layer('icons')
        if self.core.dots:
            self.map.set_cells('icons', self.core.dots, ICON_DOT)
        if self.core.energizers:
            self.map.set_cells('icons', self.core.energizers, ICON_ENERGIZER)

        if self.pacman_obj is not None and self.pacman_obj.grid is not None:
            pr, pc = self.core.player
            self.pacman_obj.grid.teleport(float(pr), float(pc))

            d = self.core.direction
            if self.pacman_obj.visual2d is not None:
                self.pacman_obj.visual2d.flip_x = (d == 'left')
            if d in ('left', 'right'):
                self.pacman_obj.transform.rz = 0.0
            elif d == 'up':
                self.pacman_obj.transform.rz = 90.0
            elif d == 'down':
                self.pacman_obj.transform.rz = -90.0

        scared = self.core.fright_ticks > 0
        for ghost, g_obj in zip(self.core.ghosts, self.ghost_objs):
            if g_obj.visual2d is not None:
                g_obj.visual2d.tint_color = (0.30, 0.45, 1.00, 1.0) if scared else ghost.color
            if g_obj.grid is not None:
                g_obj.grid.teleport(float(ghost.row), float(ghost.col))
