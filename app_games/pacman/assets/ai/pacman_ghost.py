from __future__ import annotations

import random
from typing import Any

from app_games.pacman.model.pacman_world import GhostMoveCommand

DIRECTIONS: tuple[str, ...] = ('up', 'down', 'left', 'right')
OPPOSITE_DIR: dict[str, str] = {
    'up': 'down',
    'down': 'up',
    'left': 'right',
    'right': 'left',
}


def think(self: Any, ctx: Any) -> None:
    """Autonomous Pac-Man ghost controller executed every simulation tick."""
    world = ctx.world
    if world is None or world.core.game_over or world.core.won:
        return

    ghost_idx = int(self.props.get('ghost_idx', -1))
    if ghost_idx < 0:
        return

    step_interval = float(getattr(world, 'STEP_INTERVAL', 0.20))
    dt_c = min(float(ctx.dt), 0.05)
    timer = float(self.props.get('move_timer', step_interval)) - dt_c
    if timer > 0.0:
        self.props['move_timer'] = timer
        return

    frightened = world.core.fright_ticks > 0
    self.props['move_timer'] = step_interval * (1.35 if frightened else 1.0)

    cur_dir = str(self.props.get('direction', 'up'))
    opposite = OPPOSITE_DIR.get(cur_dir, '')

    possible: list[tuple[str, tuple[int, int]]] = []
    for d_name in DIRECTIONS:
        if d_name == opposite:
            continue
        ok, pos = world.probe_ghost_move(ghost_idx, d_name)
        if ok:
            possible.append((d_name, pos))

    if not possible and opposite:
        ok, pos = world.probe_ghost_move(ghost_idx, opposite)
        if ok:
            possible.append((opposite, pos))

    if not possible:
        return

    target = ctx.nearest_enemy
    if target is not None and target.grid is not None:
        pr, pc = int(round(target.grid.row)), int(round(target.grid.col))
    else:
        pr, pc = world.core.player

    if frightened:
        possible.sort(key=lambda item: abs(item[1][0] - pr) + abs(item[1][1] - pc), reverse=True)
        chosen_dir, _ = possible[0] if random.random() < 0.75 else random.choice(possible)
    else:
        possible.sort(key=lambda item: abs(item[1][0] - pr) + abs(item[1][1] - pc))
        chosen_dir, _ = possible[0] if random.random() < 0.80 else random.choice(possible)

    self.props['direction'] = chosen_dir
    ctx.emit(GhostMoveCommand(ghost_idx=ghost_idx, direction=chosen_dir))
