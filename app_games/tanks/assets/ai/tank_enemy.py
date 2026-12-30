from __future__ import annotations

import random
from typing import Any

from app_games.tanks.model.tanks_world import TankFireCommand

def _pick_next_direction(tank: Any, world: Any) -> str:
    cur_dir = str(tank.props.get('direction', 'down'))
    opposite = {'up': 'down', 'down': 'up', 'left': 'right', 'right': 'left'}.get(cur_dir, '')

    open_dirs = [d for d in ('down', 'left', 'right', 'up') if world.can_tank_step(tank, d)]
    if not open_dirs:
        return opposite or 'down'

    forward_options = [d for d in open_dirs if d != opposite]
    candidates = forward_options if forward_options else open_dirs

    weighted: list[str] = []
    for d in candidates:
        weighted.extend([d, d] if d == 'down' else [d])
    return random.choice(weighted)

def think(self: Any, ctx: Any) -> None:
    """Autonomous enemy tank controller executed every simulation tick."""
    world = ctx.world
    if world is None or world.game_over or world.won:
        return

    dt = ctx.dt
    cd = max(0.0, float(self.props.get('fire_cooldown', 0.0)) - dt)
    self.props['fire_cooldown'] = cd

    turn_timer = float(self.props.get('ai_turn_timer', random.uniform(0.8, 2.0))) - dt
    cur_dir = str(self.props.get('direction', 'down'))

    target = ctx.nearest_enemy
    if target is not None and target.grid is not None and self.grid is not None:
        dr = target.grid.row - self.grid.row
        dc = target.grid.col - self.grid.col
        if 0.45 > abs(dc):
            aim_dir = 'down' if dr > 0 else 'up'
            if world.can_tank_step(self, aim_dir):
                cur_dir = aim_dir
        elif 0.45 > abs(dr):
            aim_dir = 'right' if dc > 0 else 'left'
            if world.can_tank_step(self, aim_dir):
                cur_dir = aim_dir

    moved = world.move_tank(self, cur_dir, dt)
    if not moved or 0.0 >= turn_timer:
        self.props['direction'] = _pick_next_direction(self, world)
        self.props['ai_turn_timer'] = random.uniform(1.1, 2.5)
    else:
        self.props['ai_turn_timer'] = turn_timer

    if 0.0 >= cd:
        ctx.emit(TankFireCommand(entity_id=self.info.entity_id))
