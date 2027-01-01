# game_kit/inputs/player3d/bindings.py
from __future__ import annotations

from typing import Any

DEFAULT_BINDINGS_3D: dict[str, tuple[str, ...]] = {
    'move_forward': ('w', 'up'),
    'move_backward': ('s', 'down'),
    'move_left': ('a', 'left'),
    'move_right': ('d', 'right'),
    'fly_up': ('e',),
    'fly_down': ('q',),
    'sprint': ('shift', 'lshift', 'rshift'),
    'crouch': ('space', 'c', 'lctrl', 'rctrl'),
    'jump': ('f',),
    'use': ('e',),
    'toggle_view': ('v',),
    'next_camera': ('tab',),
    'exit_camera': ('escape',),
    'zoom_in': ('=', '+'),
    'zoom_out': ('-', '_'),
    'slot_1': ('1',),
    'slot_2': ('2',),
    'slot_3': ('3',),
    'slot_4': ('4',),
    'slot_5': ('5',),
    'slot_6': ('6',),
    'slot_7': ('7',),
    'slot_8': ('8',),
    'slot_9': ('9',),
    'slot_0': ('0',),
}

CONTROL_PRESETS_3D: dict[str, dict[str, Any]] = {
    'spectator': {
        'allow_move': False,
        'allow_fly': True,
        'allow_combat': False,
        'allow_use': False,
        'allow_slots': False,
        'allow_zoom': True,
    },
    'character': {
        'allow_move': True,
        'allow_fly': False,
        'allow_combat': True,
        'allow_use': True,
        'allow_slots': True,
        'allow_zoom': True,
    },
    'camera_view': {
        'allow_move': False,
        'allow_fly': False,
        'allow_combat': False,
        'allow_use': False,
        'allow_slots': False,
        'allow_zoom': True,
    },
    'locked': {
        'allow_move': False,
        'allow_fly': False,
        'allow_combat': False,
        'allow_use': False,
        'allow_slots': False,
        'allow_zoom': False,
    },
}
