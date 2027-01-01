from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

from game_kit.go.components.facing import FacingController
from game_kit.go.game_object import GameObject
from game_kit.world.protocols import WorldCommand, WorldEvent
from game_kit.world.world import World
from game_kit.world.builder.world_builder import WorldBuilder
from game_kit.worlds.tile.map.tile_collision import TileCollisionSystem

TILE_GROUND = 0
TILE_BRICK = 1
TILE_STEEL = 2
TILE_WATER = 3
TILE_BASE = 4
TILE_BASE_DEAD = 5

DIR_VECTORS: dict[str, tuple[int, int]] = {
    'up': (-1, 0),
    'down': (1, 0),
    'left': (0, -1),
    'right': (0, 1),
}

DIR_ANGLES: dict[str, float] = {
    'right': 0.0,
    'up': 90.0,
    'left': 180.0,
    'down': 270.0,
}

@dataclass(frozen=True, slots=True)
class SetPlayerMoveCommand(WorldCommand):
    direction: str | None = None

@dataclass(frozen=True, slots=True)
class PlayerFireCommand(WorldCommand):
    pass

@dataclass(frozen=True, slots=True)
class TankFireCommand(WorldCommand):
    entity_id: str = ''

@dataclass(frozen=True, slots=True)
class RestartTanksCommand(WorldCommand):
    pass

@dataclass(frozen=True, slots=True)
class TanksStateChangedEvent(WorldEvent):
    score: int = 0
    lives: int = 3
    enemies_remaining: int = 10
    step_event: str = ''

@dataclass(frozen=True, slots=True)
class TanksGameOverEvent(WorldEvent):
    won: bool = False
    score: int = 0

class TanksWorld(World):
    """Headless Battle City simulation world driven by `.world` manifests and AI scripts."""

    def __init__(self) -> None:
        super().__init__(mode='tile', team_count=2, selection_enabled=False)
        self.player_tank: GameObject | None = None
        self.bullets: list[GameObject] = []
        self._held_dir: str | None = None

        self.score: int = 0
        self.lives: int = 3
        self.base_alive: bool = True
        self.game_over: bool = False
        self.won: bool = False

    @property
    def map(self) -> Any:
        tmap = self.active_map
        if tmap is None:
            raise RuntimeError('Active TileMap is not built yet.')
        return tmap

    @property
    def enemies_remaining(self) -> int:
        active_enemies = sum(
            1 for e in self.entities
            if not e.destroyed and e.info.team == 'enemy' and e.info.entity_type == 'unit'
        )
        return self.spawners.total_remaining + active_enemies

    @property
    def player_spawn(self) -> tuple[int, int]:
        raw = self.metadata.get('player_spawn', (14, 4))
        return (int(raw[0]), int(raw[1]))

    def on_spawned(self) -> None:
        self.player_tank = None
        self.bullets.clear()
        self._held_dir = None

        if not self.maps:
            return

        if not bool(self.metadata.get('keep_progress', False)):
            self.score = 0
            self.lives = 3

        self.base_alive = True
        self.game_over = False
        self.won = False

        player_obj = self.entities.get('player_tank')
        if player_obj is None:
            r, c = self.player_spawn
            player_obj = self.spawn_entity('player_tank', id='player_tank', row=float(r), col=float(c))

        player_obj.props.update(is_player=True, direction='up', fire_cooldown=0.0)
        self._apply_tank_facing(player_obj, 'up')
        self.player_tank = player_obj
        self._emit_state('reset')

    def handle_command(self, command: WorldCommand) -> None:
        if isinstance(command, SetPlayerMoveCommand):
            self._held_dir = command.direction
        elif isinstance(command, PlayerFireCommand):
            if self.player_tank is not None and not self.game_over and not self.won:
                self._try_fire(self.player_tank)
        elif isinstance(command, TankFireCommand):
            shooter = self.entities.get(command.entity_id)
            if shooter is not None and not shooter.destroyed and not self.game_over and not self.won:
                self._try_fire(shooter)
        elif isinstance(command, RestartTanksCommand):
            self.metadata['keep_progress'] = False
            WorldBuilder.reset_layers_and_entities(
                self,
                self.metadata,
                clear_layers=('board', 'canopy'),
            )

    def update_world(self, dt: float) -> None:
        if not self.maps or self.game_over or self.won:
            return

        dt_c = min(dt, 0.033)
        if self.player_tank is not None and not self.player_tank.destroyed:
            cd = float(self.player_tank.props.get('fire_cooldown', 0.0))
            self.player_tank.props['fire_cooldown'] = max(0.0, cd - dt_c)
            if self._held_dir is not None:
                self.move_tank(self.player_tank, self._held_dir, dt_c)

        self._update_bullets(dt_c)

    @staticmethod
    def _apply_tank_facing(obj: GameObject, direction: str) -> None:
        if obj.visual2d is not None:
            obj.visual2d.flip_x = False
        obj.transform.rz = DIR_ANGLES.get(direction, 0.0)
        if isinstance(obj.facing, FacingController):
            obj.facing.set_direction(obj, direction)

    def move_tank(self, tank: GameObject, direction: str, dt: float) -> bool:
        if tank.grid is None:
            return False
        tank.props['direction'] = direction
        self._apply_tank_facing(tank, direction)

        dr, dc = DIR_VECTORS[direction]
        step = tank.grid.speed * dt
        new_r = tank.grid.row + dr * step
        new_c = tank.grid.col + dc * step

        if dr != 0:
            aligned_c = round(tank.grid.col)
            if 0.26 >= abs(tank.grid.col - aligned_c) and not self._is_rect_blocked(new_r, float(aligned_c), tank):
                new_c = float(aligned_c)
        elif dc != 0:
            aligned_r = round(tank.grid.row)
            if 0.26 >= abs(tank.grid.row - aligned_r) and not self._is_rect_blocked(float(aligned_r), new_c, tank):
                new_r = float(aligned_r)

        if not self._is_rect_blocked(new_r, new_c, tank):
            tank.grid.row = new_r
            tank.grid.col = new_c
            return True
        return False

    def can_tank_step(self, tank: GameObject, direction: str) -> bool:
        if tank.grid is None:
            return False
        dr, dc = DIR_VECTORS[direction]
        probe = 0.25
        test_r = tank.grid.row + dr * probe
        test_c = tank.grid.col + dc * probe
        if dr != 0 and 0.26 >= abs(tank.grid.col - round(tank.grid.col)):
            test_c = float(round(tank.grid.col))
        elif dc != 0 and 0.26 >= abs(tank.grid.row - round(tank.grid.row)):
            test_r = float(round(tank.grid.row))
        return not self._is_rect_blocked(test_r, test_c, tank)

    def _is_rect_blocked(self, row: float, col: float, ignore_obj: GameObject | None) -> bool:
        half = 0.40
        cx, cy = col + 0.5, row + 0.5
        left, right = cx - half, cx + half
        top, bottom = cy - half, cy + half

        if not (left >= 0.0 and self.map.cols >= right and top >= 0.0 and self.map.rows >= bottom):
            return True

        min_r = max(0, int(math.floor(top)))
        max_r = min(self.map.rows - 1, int(math.floor(bottom - 1e-5)))
        min_c = max(0, int(math.floor(left)))
        max_c = min(self.map.cols - 1, int(math.floor(right - 1e-5)))

        for r in range(min_r, max_r + 1):
            for c in range(min_c, max_c + 1):
                if self.map.get_tile('board', r, c) in (TILE_BRICK, TILE_STEEL, TILE_WATER, TILE_BASE, TILE_BASE_DEAD):
                    return True

        for other in self.entities:
            if other is ignore_obj or other.destroyed or other.grid is None:
                continue
            if other.info.entity_type != 'unit':
                continue
            if not (abs((other.grid.col + 0.5) - cx) >= 0.80 or abs((other.grid.row + 0.5) - cy) >= 0.80):
                return True

        return False

    def _try_fire(self, tank: GameObject) -> None:
        if tank.grid is None or float(tank.props.get('fire_cooldown', 0.0)) > 0.0:
            return
        is_player = bool(tank.props.get('is_player', False))
        if is_player and sum(1 for b in self.bullets if not b.destroyed and b.props.get('from_player')) >= 2:
            return

        tank.props['fire_cooldown'] = 0.42 if is_player else 1.15
        direction = str(tank.props.get('direction', 'up'))
        dr, dc = DIR_VECTORS[direction]

        b_obj = self.spawn_entity(
            'bullet',
            row=tank.grid.row + dr * 0.45,
            col=tank.grid.col + dc * 0.45,
            props={'from_player': is_player, 'dr': dr, 'dc': dc},
        )
        self._apply_tank_facing(b_obj, direction)
        self.bullets.append(b_obj)

    def _update_bullets(self, dt: float) -> None:
        for bullet in list(self.bullets):
            if bullet.destroyed or bullet.grid is None:
                continue

            dr = int(bullet.props.get('dr', 0))
            dc = int(bullet.props.get('dc', 0))
            from_player = bool(bullet.props.get('from_player', False))

            bullet.grid.row += dr * bullet.grid.speed * dt
            bullet.grid.col += dc * bullet.grid.speed * dt

            cx = bullet.grid.col + 0.5
            cy = bullet.grid.row + 0.5

            if cx >= self.map.cols or cy >= self.map.rows or not (cx >= 0.0 and cy >= 0.0):
                bullet.destroy(self)
                continue

            hit_other = False
            for other in self.bullets:
                if other is bullet or other.destroyed:
                    continue
                if from_player == bool(other.props.get('from_player', False)):
                    continue
                if TileCollisionSystem.check_collision(bullet, other)[0]:
                    bullet.destroy(self)
                    other.destroy(self)
                    self.spawn_entity('explosion', row=bullet.grid.row, col=bullet.grid.col, scale=0.8)
                    hit_other = True
                    break
            if hit_other:
                continue

            tr, tc = int(math.floor(cy)), int(math.floor(cx))
            tile = self.map.get_tile('board', tr, tc)
            if tile == TILE_BRICK:
                self.map.set_tile('board', tr, tc, TILE_GROUND)
                bullet.destroy(self)
                self.spawn_entity('explosion', row=float(tr), col=float(tc), scale=1.0)
                continue
            if tile == TILE_STEEL:
                bullet.destroy(self)
                self.spawn_entity('explosion', row=bullet.grid.row, col=bullet.grid.col, scale=0.75)
                continue
            if tile == TILE_BASE:
                self.map.set_tile('board', tr, tc, TILE_BASE_DEAD)
                bullet.destroy(self)
                self.spawn_entity('explosion', row=float(tr), col=float(tc), scale=2.2)
                self.base_alive = False
                self.game_over = True
                self._emit_state('base_destroyed')
                self.emit_event(TanksGameOverEvent(won=False, score=self.score))
                break

            for target in list(self.entities):
                if target.destroyed or target.grid is None or target.info.entity_type != 'unit':
                    continue
                if from_player and target.info.team != 'enemy':
                    continue
                if not from_player and target is not self.player_tank:
                    continue
                if not TileCollisionSystem.check_collision(bullet, target)[0]:
                    continue

                bullet.destroy(self)
                self.spawn_entity('explosion', row=target.grid.row, col=target.grid.col, scale=1.7)

                if from_player:
                    target.destroy(self)
                    self.score += 100
                    self._emit_state('enemy_killed')
                    if self.enemies_remaining == 1:
                        self.won = True
                        self.emit_event(TanksGameOverEvent(won=True, score=self.score))
                else:
                    self.lives = max(0, self.lives - 1)
                    if self.lives == 0:
                        target.destroy(self)
                        self.player_tank = None
                        self.game_over = True
                        self._emit_state('player_dead')
                        self.emit_event(TanksGameOverEvent(won=False, score=self.score))
                    else:
                        pr, pc = self.player_spawn
                        target.grid.teleport(float(pr), float(pc))
                        target.props['direction'] = 'up'
                        self._apply_tank_facing(target, 'up')
                        self._emit_state('player_hit')
                break

        self.bullets = [b for b in self.bullets if not b.destroyed]

    def _emit_state(self, step_event: str) -> None:
        self.emit_event(
            TanksStateChangedEvent(
                score=self.score,
                lives=self.lives,
                enemies_remaining=self.enemies_remaining,
                step_event=step_event,
            )
        )
