from __future__ import annotations

from typing import Any


def parse_tint(cfg: dict[str, Any]) -> tuple[float, float, float, float]:
    raw = cfg.get('tint_color') or cfg.get('tint')
    if isinstance(raw, (list, tuple)) and len(raw) >= 4:
        return (float(raw[0]), float(raw[1]), float(raw[2]), float(raw[3]))
    return (1.0, 1.0, 1.0, 1.0)


def parse_vec3(raw: Any, default: tuple[float, float, float] = (0.0, 0.0, 0.0)) -> tuple[float, float, float]:
    if isinstance(raw, (list, tuple)) and len(raw) >= 2:
        return (
            float(raw[0]),
            float(raw[1]),
            float(raw[2]) if len(raw) >= 3 else default[2],
        )
    return default


def parse_scale(raw_scale: Any, cfg: dict[str, Any]) -> tuple[float, float, float]:
    if isinstance(raw_scale, (list, tuple)) and len(raw_scale) >= 2:
        return (
            float(raw_scale[0]),
            float(raw_scale[1]),
            float(raw_scale[2]) if len(raw_scale) >= 3 else 1.0,
        )
    if isinstance(raw_scale, (int, float)):
        s = float(raw_scale)
        return (s, s, s)
    return (
        float(cfg.get('scale_x', 1.0)),
        float(cfg.get('scale_y', 1.0)),
        float(cfg.get('scale_z', 1.0)),
    )
