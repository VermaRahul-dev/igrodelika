from __future__ import annotations

from typing import Any

DEFAULT_BINDINGS_GRID: dict[str, tuple[str, ...]] = {
    'up': ('w', 'up'),
    'down': ('s', 'down'),
    'left': ('a', 'left'),
    'right': ('d', 'right'),
    'action': ('space', 'enter', 'x', 'j'),
    'secondary': ('c', 'k'),
    'undo': ('z', 'backspace'),
    'restart': ('r',),
    'pause': ('p', 'escape'),
    'stop': ('h',),
    'ctrl': ('lctrl', 'rctrl', 'ctrl'),
    'shift': ('lshift', 'rshift', 'shift'),
}

CONTROL_PRESETS_GRID: dict[str, dict[str, Any]] = {
    'turn_step': {
        'mode': 'turn_step',
        'use_dir_stack': True,
        'use_buffer': False,
        'use_swipe': True,
        'use_pointer': False,
    },
    'arcade_flow': {
        'mode': 'arcade_flow',
        'use_dir_stack': False,
        'use_buffer': True,
        'use_swipe': True,
        'use_pointer': False,
    },
    'arcade_hold': {
        'mode': 'arcade_hold',
        'use_dir_stack': True,
        'use_buffer': False,
        'use_swipe': False,
        'use_pointer': True,
    },
    'board_swipe': {
        'mode': 'board_swipe',
        'use_dir_stack': False,
        'use_buffer': False,
        'use_swipe': True,
        'use_pointer': False,
    },
    'board_cursor': {
        'mode': 'board_cursor',
        'use_dir_stack': False,
        'use_buffer': False,
        'use_swipe': False,
        'use_pointer': True,
    },
    'rts': {
        'mode': 'rts',
        'use_dir_stack': False,
        'use_buffer': False,
        'use_swipe': False,
        'use_pointer': True,
    },
}

DIR_MAP: dict[str, tuple[int, int]] = {
    'up': (-1, 0),
    'down': (1, 0),
    'left': (0, -1),
    'right': (0, 1),
}
