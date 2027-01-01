from __future__ import annotations

from typing import Any

from ..components.audio_emitter import AudioEmitter, SoundCue
from ..components.trigger_zone import TriggerZone


class BehaviorBuilder:
    """Builds AudioEmitter, AIComponent, and TriggerZone components."""

    @staticmethod
    def build_audio(cfg: dict[str, Any]) -> AudioEmitter | None:
        raw_audio = cfg.get('audio') or cfg.get('sounds')
        if not raw_audio:
            return None
        if isinstance(raw_audio, str):
            return AudioEmitter(on_spawn=SoundCue.from_spec(raw_audio))
        if isinstance(raw_audio, dict):
            if any(k in raw_audio for k in ('on_spawn', 'on_destroy', 'states')):
                return AudioEmitter(
                    on_spawn=raw_audio.get('on_spawn'),
                    on_destroy=raw_audio.get('on_destroy'),
                    states=raw_audio.get('states') or {},
                    spatial=bool(raw_audio.get('spatial', True)),
                )
            on_spawn = raw_audio.get('spawn') or raw_audio.get('default')
            on_destroy = raw_audio.get('destroy')
            states = {k: v for k, v in raw_audio.items() if k not in ('spawn', 'default', 'destroy')}
            return AudioEmitter(on_spawn=on_spawn, on_destroy=on_destroy, states=states)
        return None

    @staticmethod
    def build_trigger(cfg: dict[str, Any]) -> TriggerZone | None:
        trig_cfg = cfg.get('trigger')
        mods = cfg.get('modifiers')
        if not isinstance(trig_cfg, dict) and not isinstance(mods, dict):
            return None
        t = trig_cfg if isinstance(trig_cfg, dict) else {}
        return TriggerZone(
            radius=float(t.get('radius', cfg.get('radius', 2.0))),
            modifiers=dict(t.get('modifiers') or mods or {}),
            affect_teams=set(t['affect_teams']) if 'affect_teams' in t else None,
            ignore_tags=set(t.get('ignore_tags') or ()),
            active=bool(t.get('active', True)),
        )

    @staticmethod
    def build_ai(cfg: dict[str, Any]) -> Any:
        raw_ai = cfg.get('ai')
        if not raw_ai:
            return None
        from asset_kit.manager.asset_manager import AssetManager
        from game_kit.ai.system import AIComponent

        mgr = AssetManager.default()
        names = [raw_ai] if isinstance(raw_ai, str) else list(raw_ai)
        blueprints = [mgr.load_ai(str(n).strip()) for n in names if isinstance(n, str) and n.strip()]
        if not blueprints:
            return None
        tick_interval = float(cfg.get('ai_tick_interval', 0.0))
        return AIComponent(blueprints=blueprints, tick_interval=tick_interval)
