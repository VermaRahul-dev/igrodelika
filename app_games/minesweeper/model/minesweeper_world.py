from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from game_kit.world.protocols import WorldCommand, WorldEvent
from game_kit.world.world import World
from model.minesweeper_core import MinesweeperCore


@dataclass(frozen=True, slots=True)
class RevealCellCommand(WorldCommand):
    row: int = 0
    col: int = 0


@dataclass(frozen=True, slots=True)
class ToggleFlagCommand(WorldCommand):
    row: int = 0
    col: int = 0


@dataclass(frozen=True, slots=True)
class BoardCellsChangedEvent(WorldEvent):
    cells: tuple[tuple[int, int], ...]
    remaining_mines: int
    first_move: bool


@dataclass(frozen=True, slots=True)
class MinesweeperGameOverEvent(WorldEvent):
    won: bool
    boom_cell: tuple[int, int] | None = None


class MinesweeperWorld(World):
    """Автономный мир Сапёра, связывающий MinesweeperCore с TileMap и событиями."""

    TOKEN_TO_ICON_ID = {
        'closed': 0,
        'empty': 0,
        **{f'number_{i}': i for i in range(1, 9)},
        'flag': 9,
        'wrong_flag': 10,
        'mine': 11,
        'mine_exploded': 12,
    }

    def __init__(self) -> None:
        super().__init__(mode='tile', team_count=1, selection_enabled=False)
        self.core: MinesweeperCore = MinesweeperCore(1, 1, 0)

    @property
    def map(self) -> Any:
        tmap = self.active_map
        if tmap is None:
            raise RuntimeError('Active TileMap is not built yet.')
        return tmap

    def on_spawned(self) -> None:
        """Создать логическое ядро Сапёра под размеры активной карты и число мин из манифеста."""
        if not self.maps:
            return
        mines = int(self.metadata.get('mines', 10))
        self.core = MinesweeperCore(self.map.rows, self.map.cols, mines)

    def handle_command(self, command: WorldCommand) -> None:
        if isinstance(command, RevealCellCommand):
            self._do_reveal(command.row, command.col)
        elif isinstance(command, ToggleFlagCommand):
            self._do_flag(command.row, command.col)

    def _do_reveal(self, row: int, col: int) -> None:
        if self.core.game_over:
            return
        was_first = self.core.first_click
        status, changed = self.core.reveal(row, col)
        if status == 'ignored':
            return

        self._project_to_tilemap(changed)
        self.emit_event(BoardCellsChangedEvent(
            cells=tuple(changed),
            remaining_mines=self.core.remaining_mines,
            first_move=was_first,
        ))

        if status == 'boom':
            self.spawn_entity('explosion', id=f'boom_{row}_{col}', row=float(row), col=float(col))
            self.emit_event(MinesweeperGameOverEvent(won=False, boom_cell=(row, col)))
        elif status == 'win':
            self.emit_event(MinesweeperGameOverEvent(won=True))

    def _do_flag(self, row: int, col: int) -> None:
        if self.core.game_over:
            return
        changed = self.core.toggle_flag(row, col)
        if changed:
            self._project_to_tilemap(changed)
            self.emit_event(BoardCellsChangedEvent(
                cells=tuple(changed),
                remaining_mines=self.core.remaining_mines,
                first_move=False,
            ))

    def _project_to_tilemap(self, cells: list[tuple[int, int]]) -> None:
        for r, c in cells:
            token = self.core.get_cell_token(r, c)
            bg_id = 2 if token == 'mine_exploded' else (0 if token in ('closed', 'flag') else 1)
            icon_id = self.TOKEN_TO_ICON_ID.get(token, 0)
            self.map.set_tile('board', r, c, bg_id)
            self.map.set_tile('icons', r, c, icon_id)
