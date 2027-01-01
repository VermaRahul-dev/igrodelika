from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from game_kit.world.protocols import WorldCommand, WorldEvent
from game_kit.world.world import World
from game_kit.world.builder.world_builder import WorldBuilder
from model.battleship_core import BattleshipCore

CELL_WATER = 0
CELL_SHIP = 1
CELL_HIT = 2
CELL_SUNK = 3
CELL_PREVIEW_OK = 4
CELL_PREVIEW_BAD = 5

ICON_NONE = 0
ICON_MISS = 1
ICON_FIRE = 2

@dataclass(frozen=True, slots=True)
class BotPlaceFleetCommand(WorldCommand):
    """Команда от AI-скрипта бота: применить расстановку вражеского флота."""
    placements: tuple[tuple[int, int, int, bool], ...] = ()

@dataclass(frozen=True, slots=True)
class BotShootCommand(WorldCommand):
    """Команда от AI-скрипта бота: произвести выстрел по клетке игрока."""
    row: int = 0
    col: int = 0

@dataclass(frozen=True, slots=True)
class BotFleetPlacedEvent(WorldEvent):
    """Событие: AI-бот завершил расстановку своего флота."""

@dataclass(frozen=True, slots=True)
class BotShotEvent(WorldEvent):
    """Событие: AI-бот совершил выстрел по полю игрока."""
    row: int = 0
    col: int = 0
    result: str = ''

class BattleshipBoardWorld(World):
    """Отдельное поле 10x10 (свой флот или радар противника) поверх единого World."""

    def __init__(self, core: BattleshipCore, *, is_enemy: bool) -> None:
        super().__init__(mode='tile', team_count=1, selection_enabled=False)
        self.core = core
        self.is_enemy = is_enemy
        self._fx_seq: int = 0

    @property
    def map(self) -> Any:
        tmap = self.active_map
        if tmap is None:
            raise RuntimeError('Active TileMap is not built yet.')
        return tmap

    def on_spawned(self) -> None:
        if not self.maps:
            return
        if self.is_enemy and 'bot_captain' in self.object_types:
            self.spawn_entity('bot_captain', id='bot_captain')
        self.sync_from_core()

    def set_tileset(self, tileset_name: str) -> None:
        if self.maps and self.map is not None:
            self.map.set_tileset(tileset_name)

    def reset_board(self) -> None:
        WorldBuilder.reset_layers_and_entities(
            self,
            self.metadata,
            clear_layers=('board', 'icons'),
        )

    def spawn_boom(self, row: int, col: int, scale: float = 1.6) -> None:
        self._fx_seq += 1
        self.spawn_entity(
            'explosion',
            id=f'boom_{id(self)}_{self._fx_seq}',
            row=float(row),
            col=float(col),
            scale=scale,
        )

    def handle_command(self, command: WorldCommand) -> None:
        if isinstance(command, BotPlaceFleetCommand):
            if self.is_enemy and self.core.apply_enemy_fleet(command.placements):
                self.sync_from_core()
                self.emit_event(BotFleetPlacedEvent())
        elif isinstance(command, BotShootCommand):
            if not self.is_enemy:
                return
            res = self.core.receive_bot_shot(command.row, command.col)
            if res != 'invalid':
                self.emit_event(BotShotEvent(row=command.row, col=command.col, result=res))

    def sync_from_core(self) -> None:
        if not self.maps:
            return
        state = self.core.enemy_board if self.is_enemy else self.core.player_board
        show_ships = (not self.is_enemy) or (self.core.phase == 'over')

        for r in range(self.core.size):
            for c in range(self.core.size):
                pos = (r, c)
                ship = state.cell_to_ship.get(pos)

                if pos in state.hits:
                    cell_type = CELL_SUNK if (ship and ship.is_sunk) else CELL_HIT
                    icon_type = ICON_FIRE
                elif pos in state.misses:
                    cell_type = CELL_WATER
                    icon_type = ICON_MISS
                elif show_ships and ship is not None:
                    cell_type = CELL_SHIP
                    icon_type = ICON_NONE
                else:
                    cell_type = CELL_WATER
                    icon_type = ICON_NONE

                self.map.set_tile('board', r, c, cell_type)
                self.map.set_tile('icons', r, c, icon_type)

        if (
            not self.is_enemy
            and self.core.phase == 'setup'
            and self.core.holding_length is not None
            and self.core.hover_cell is not None
        ):
            hr, hc = self.core.hover_cell
            valid = state.can_place_ship(hr, hc, self.core.holding_length, self.core.holding_horizontal)
            preview_id = CELL_PREVIEW_OK if valid else CELL_PREVIEW_BAD
            for r, c in state.get_ship_cells(hr, hc, self.core.holding_length, self.core.holding_horizontal):
                if 0 <= r < self.core.size and 0 <= c < self.core.size:
                    self.map.set_tile('board', r, c, preview_id)
