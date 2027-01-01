from __future__ import annotations

from typing import Any


def deep_merge_spec(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """Recursively merge `override` on top of `base` without mutating inputs."""
    result: dict[str, Any] = dict(base)
    for key, val in override.items():
        if key in result and isinstance(result[key], dict) and isinstance(val, dict):
            result[key] = deep_merge_spec(result[key], val)
        else:
            result[key] = val
    return result


def parse_rgba(raw_col: Any, default: tuple[float, float, float, float] = (1.0, 1.0, 1.0, 1.0)) -> tuple[float, float, float, float]:
    if isinstance(raw_col, (list, tuple)) and len(raw_col) >= 3:
        return (
            float(raw_col[0]),
            float(raw_col[1]),
            float(raw_col[2]),
            float(raw_col[3]) if len(raw_col) >= 4 else 1.0,
        )
    return default


def parse_vec3(raw: Any, default: tuple[float, float, float] = (0.0, 0.0, 0.0)) -> tuple[float, float, float]:
    if isinstance(raw, (list, tuple)):
        return (
            float(raw[0]) if len(raw) >= 1 else default[0],
            float(raw[1]) if len(raw) >= 2 else default[1],
            float(raw[2]) if len(raw) >= 3 else default[2],
        )
    if isinstance(raw, (int, float)):
        return (0.0, float(raw), 0.0)
    return default


def parse_scale(raw_scale: Any) -> tuple[float, float, float]:
    if isinstance(raw_scale, (int, float)):
        s = float(raw_scale)
        return (s, s, s)
    if isinstance(raw_scale, (list, tuple)) and len(raw_scale) >= 3:
        return (float(raw_scale[0]), float(raw_scale[1]), float(raw_scale[2]))
    return (1.0, 1.0, 1.0)
