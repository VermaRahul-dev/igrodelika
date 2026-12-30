from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

DIRTY_POS: int = 1

_TILE_BLOCK_DEFAULTS: dict[str, bool] = {
    'unit': False,
    'building': True,
    'resource': True,
    'item': False,
    'decoration': True,
    'effect': False,
    'trigger': False,
    'projectile': False,
}

@dataclass(slots=True)
class GridBody:
    """Tile-grid spatial state, Sokoban discrete step movement, and 2.5D jump elevation."""

    tile_size: float = 1.0
    speed: float = 4.0
    blocks_cell: bool | None = None
    pushable: bool = False
    footprint: tuple[int, int] = (1, 1)
    solid_cells: set[tuple[int, int]] | None = None
    vision_radius: int = 0
    map_name: str = 'main'
    tile_layer: str = 'objects'
    movement_domain: str = 'ground'
    submerged: bool = False
    show_route: bool = False

    # --- 2.5D jump elevation ---
    jump_z: float = 0.0
    vz: float = 0.0
    jump_gravity: float = -980.0

    # --- Callbacks ---
    on_bump: Callable[[Any, int, int, Any], None] | None = None
    on_push: Callable[[Any, Any, int, int, Any], bool] | None = None

    # --- Internal grid movement state ---
    _owner: Any = field(default=None, init=False, repr=False)
    _is_moving_grid: bool = field(default=False, init=False, repr=False)
    _target_row: float = field(default=0.0, init=False, repr=False)
    _target_col: float = field(default=0.0, init=False, repr=False)
    _held_dir: tuple[int, int] | None = field(default=None, init=False, repr=False)
    _buffered_dir: tuple[int, int] | None = field(default=None, init=False, repr=False)

    def __post_init__(self) -> None:
        self.tile_size = float(self.tile_size) if self.tile_size else 1.0
        self.speed = float(self.speed)
        self.footprint = (int(self.footprint[0]), int(self.footprint[1]))
        if self.solid_cells is not None:
            self.solid_cells = {(int(r), int(c)) for r, c in self.solid_cells}

    def on_attach(self, owner: Any) -> None:
        self._owner = owner
        if self.blocks_cell is None:
            self.blocks_cell = _TILE_BLOCK_DEFAULTS.get(owner.info.entity_type, False)
        self._target_row = self.row
        self._target_col = self.col

    # --- Grid coordinates ---

    @property
    def row(self) -> float:
        return (self._owner.transform.ty / self.tile_size) if self._owner is not None else 0.0

    @row.setter
    def row(self, value: float) -> None:
        if self._owner is not None:
            self._owner.transform.ty = float(value) * self.tile_size

    @property
    def col(self) -> float:
        return (self._owner.transform.tx / self.tile_size) if self._owner is not None else 0.0

    @col.setter
    def col(self, value: float) -> None:
        if self._owner is not None:
            self._owner.transform.tx = float(value) * self.tile_size

    @property
    def cell(self) -> tuple[int, int]:
        return (round(self.row), round(self.col))

    @property
    def is_moving_grid(self) -> bool:
        return self._is_moving_grid

    @property
    def occupied_cells(self) -> list[tuple[int, int]]:
        r0, c0 = self.cell
        rows_span, cols_span = self.footprint
        if self.solid_cells is not None:
            return [(r0 + dr, c0 + dc) for dr, dc in self.solid_cells]
        return [
            (r0 + dr, c0 + dc)
            for dr in range(rows_span)
            for dc in range(cols_span)
        ]

    @property
    def center_xy(self) -> tuple[float, float]:
        fp_r, fp_c = self.footprint
        return (self.col + fp_c * 0.5, self.row + fp_r * 0.5)

    def teleport(self, row: float, col: float) -> None:
        if self._owner is None:
            return
        self._owner.transform.set_pos(float(col) * self.tile_size, float(row) * self.tile_size)
        self._target_row = float(row)
        self._target_col = float(col)
        self._is_moving_grid = False
        self._buffered_dir = None
        self._owner._mark_dirty(DIRTY_POS)

    def snap_to_grid(self) -> None:
        if self._owner is None:
            return
        r, c = self.cell
        self._target_row = float(r)
        self._target_col = float(c)
        self._owner.transform.set_pos(self._target_col * self.tile_size, self._target_row * self.tile_size)
        self._is_moving_grid = False
        self._buffered_dir = None

    def jump_25d(self, impulse: float = 360.0) -> bool:
        if self.jump_z <= 0.0:
            self.vz = float(impulse)
            if self._owner is not None:
                self._owner._mark_dirty(DIRTY_POS)
            return True
        return False

    # --- Discrete Sokoban movement ---

    def set_held_direction(self, direction: tuple[int, int] | None, world: Any = None) -> None:
        self._held_dir = direction
        if direction is not None:
            if self._is_moving_grid:
                self._buffered_dir = direction
            else:
                self.move_grid_step(direction[0], direction[1], world=world)

    def move_grid_step(self, dr: int, dc: int, world: Any = None) -> bool:
        if self._owner is None or (dr == 0 and dc == 0):
            return False
        if self._is_moving_grid:
            self._buffered_dir = (dr, dc)
            return False

        cur_r, cur_c = self.cell
        next_r, next_c = cur_r + dr, cur_c + dc

        if not self._can_enter_cell(cur_r, cur_c, next_r, next_c, dr, dc, world):
            if self.on_bump is not None:
                self.on_bump(self._owner, dr, dc, world)
            return False

        self._target_row = float(next_r)
        self._target_col = float(next_c)
        self._is_moving_grid = True
        return True

    def _can_enter_cell(
        self,
        cur_r: int,
        cur_c: int,
        next_r: int,
        next_c: int,
        dr: int,
        dc: int,
        world: Any,
    ) -> bool:
        if world is None:
            return True

        tile_map = world.map if hasattr(world, 'map') else world
        if hasattr(tile_map, 'can_traverse_step'):
            if not tile_map.can_traverse_step(cur_r, cur_c, next_r, next_c, domain=self.movement_domain):
                return False
        elif hasattr(tile_map, 'is_passable'):
            if not tile_map.is_passable(next_r, next_c, domain=self.movement_domain):
                return False

        neighbors = world.entities.at_cell(next_r, next_c) if hasattr(world, 'entities') else ()
        for other in neighbors:
            if other is self._owner or other.destroyed or other.grid is None or not other.grid.blocks_cell:
                continue
            if other.grid.movement_domain != self.movement_domain:
                continue
            if other.grid.pushable:
                if self.on_push is not None and not self.on_push(self._owner, other, dr, dc, world):
                    return False
                if not other.grid.move_grid_step(dr, dc, world=world):
                    return False
            else:
                return False

        return True

    def update(self, owner: Any, dt: float, world: Any = None) -> None:
        if dt <= 0.0:
            return

        if self.jump_z > 0.0 or self.vz != 0.0:
            self.vz += self.jump_gravity * dt
            self.jump_z += self.vz * dt
            if self.jump_z <= 0.0:
                self.jump_z = 0.0
                self.vz = 0.0
            owner._mark_dirty(DIRTY_POS)

        if not self._is_moving_grid:
            if self._held_dir is not None:
                self.move_grid_step(self._held_dir[0], self._held_dir[1], world=world)
            return

        target_x = self._target_col * self.tile_size
        target_y = self._target_row * self.tile_size
        max_step = self.speed * self.tile_size * dt

        if owner.transform.step_towards_2d(target_x, target_y, max_step):
            owner.transform.set_pos(target_x, target_y)
            self._is_moving_grid = False
            next_dir = self._buffered_dir if self._buffered_dir is not None else self._held_dir
            self._buffered_dir = None
            if next_dir is not None:
                self.move_grid_step(next_dir[0], next_dir[1], world=world)


    @property
    def depth_row(self) -> float:
        return self.row + (self.footprint[0] - 1) * 0.5

__all__ = [
    'GridBody',
]
