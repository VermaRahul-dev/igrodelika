from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import Any

@dataclass(slots=True)
class SoundCue:
    """Declarative sound trigger configuration for an entity state or lifecycle event."""

    sound: str
    volume: float = 1.0
    loop: bool = False
    channels: int = 4
    min_distance: float = 2.0
    max_distance: float = 35.0
    cooldown: float = 0.0

    @classmethod
    def from_spec(cls, spec: Any) -> SoundCue | None:
        if isinstance(spec, cls):
            return spec
        if isinstance(spec, str) and spec.strip():
            return cls(sound=spec.strip())
        if isinstance(spec, dict):
            name = str(spec.get('sound') or spec.get('name') or '').strip()
            if not name:
                return None
            return cls(
                sound=name,
                volume=float(spec.get('volume', 1.0)),
                loop=bool(spec.get('loop', False)),
                channels=int(spec.get('channels', 4)),
                min_distance=float(spec.get('min_distance', 2.0)),
                max_distance=float(spec.get('max_distance', 35.0)),
                cooldown=float(spec.get('cooldown', 0.0)),
            )
        return None

@dataclass(slots=True)
class AudioEmitter:
    """Component driving state-based and lifecycle sound cues with optional 3D distance attenuation."""

    on_spawn: SoundCue | None = None
    on_destroy: SoundCue | None = None
    states: dict[str, SoundCue] = field(default_factory=dict)
    spatial: bool = True

    _active_loop: Any = field(default=None, init=False, repr=False)
    _active_loop_state: str = field(default='', init=False, repr=False)
    _last_state: str = field(default='', init=False, repr=False)
    _cooldowns: dict[str, float] = field(default_factory=dict, init=False, repr=False)

    def __post_init__(self) -> None:
        if self.on_spawn is not None and not isinstance(self.on_spawn, SoundCue):
            self.on_spawn = SoundCue.from_spec(self.on_spawn)
        if self.on_destroy is not None and not isinstance(self.on_destroy, SoundCue):
            self.on_destroy = SoundCue.from_spec(self.on_destroy)
        if self.states:
            normalized: dict[str, SoundCue] = {}
            for k, v in self.states.items():
                cue = SoundCue.from_spec(v)
                if cue is not None:
                    normalized[str(k).strip().lower()] = cue
            self.states = normalized

    def on_attach(self, owner: Any) -> None:
        if self.on_spawn is not None:
            self.play_cue(self.on_spawn, owner)

    def on_detach(self, owner: Any) -> None:
        self.stop_loop()

    def update(self, owner: Any, dt: float, world: Any = None) -> None:
        if self._cooldowns:
            for k in list(self._cooldowns.keys()):
                rem = self._cooldowns[k] - dt
                if rem <= 0.0:
                    del self._cooldowns[k]
                else:
                    self._cooldowns[k] = rem

    def sync_state(self, state: str, owner: Any, world: Any = None) -> None:
        st = str(state or 'idle').strip().lower()
        if st == self._last_state:
            return
        self._last_state = st

        cue = self.states.get(st)
        if cue is None:
            self.stop_loop()
            return
        if cue.loop:
            if self._active_loop_state != st:
                self.stop_loop()
                self._start_loop(cue, owner, world=world)
                self._active_loop_state = st
        else:
            self.stop_loop()
            self.play_cue(cue, owner, world=world)

    def play_event(self, event_name: str, owner: Any, world: Any = None) -> None:
        key = str(event_name).strip().lower()
        if key == '__spawn__' and self.on_spawn is not None:
            self.play_cue(self.on_spawn, owner, world=world)
            return
        if key == '__destroy__' and self.on_destroy is not None:
            self.play_cue(self.on_destroy, owner, world=world)
            return
        cue = self.states.get(key)
        if cue is not None:
            self.play_cue(cue, owner, world=world)

    def stop_loop(self) -> None:
        if self._active_loop is not None:
            stop_fn = getattr(self._active_loop, 'stop', None)
            if callable(stop_fn):
                stop_fn()
            self._active_loop = None
            self._active_loop_state = ''

    def _compute_volume(self, cue: SoundCue, owner: Any, world: Any) -> float:
        vol = cue.volume
        if not self.spatial or world is None or owner is None:
            return vol
        cam = getattr(world, 'active_camera', None)
        if cam is None or not hasattr(cam, 'position'):
            return vol

        ox, oy, oz = owner.transform.position
        cx, cy, cz = cam.position
        dist = math.sqrt((ox - cx) ** 2 + (oy - cy) ** 2 + (oz - cz) ** 2)
        if dist <= cue.min_distance:
            return vol
        if dist >= cue.max_distance:
            return 0.0
        span = max(1e-4, cue.max_distance - cue.min_distance)
        atten = 1.0 - (dist - cue.min_distance) / span
        return vol * atten

    def play_cue(self, cue: SoundCue, owner: Any, world: Any = None) -> None:
        if cue.cooldown > 0.0 and cue.sound in self._cooldowns:
            return

        vol = self._compute_volume(cue, owner, world)
        if vol <= 0.005:
            return

        from asset_kit.manager.asset_manager import AssetManager

        pool = AssetManager.default().load_sound_pool(cue.sound, channels=cue.channels)
        if pool is not None:
            pool.play(volume=vol, loop=False)
            if cue.cooldown > 0.0:
                self._cooldowns[cue.sound] = cue.cooldown

    def _start_loop(self, cue: SoundCue, owner: Any, world: Any = None) -> None:
        vol = self._compute_volume(cue, owner, world)
        from asset_kit.manager.asset_manager import AssetManager

        snd = AssetManager.default().load_sound(cue.sound)
        if snd is not None:
            if hasattr(snd, 'loop'):
                snd.loop = True
            if hasattr(snd, 'volume'):
                snd.volume = vol
            play_fn = getattr(snd, 'play', None)
            if callable(play_fn):
                play_fn()
            self._active_loop = snd

__all__ = [
    'SoundCue',
    'AudioEmitter',
]
