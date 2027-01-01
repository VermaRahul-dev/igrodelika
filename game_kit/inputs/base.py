from __future__ import annotations

from typing import Any

from input_kit.state import InputState


class BaseInputController:
    """Base class for gameplay input controllers with custom bindings, presets, and actor possession."""

    DEFAULT_BINDINGS: dict[str, tuple[str, ...]] = {}
    CONTROL_PRESETS: dict[str, dict[str, Any]] = {}
    DEFAULT_PRESET: str = 'default'

    def __init__(
        self,
        *,
        preset: str | None = None,
        bindings: dict[str, tuple[str, ...] | list[str] | str] | None = None,
    ) -> None:
        self.enabled: bool = True
        self.bindings: dict[str, tuple[str, ...]] = dict(self.DEFAULT_BINDINGS)
        if bindings:
            self.set_bindings(bindings)

        self.preset: str = self.DEFAULT_PRESET
        self.rules: dict[str, Any] = {}
        self.set_preset(preset or self.DEFAULT_PRESET)

        self.actor: Any = None
        self._possess_stack: list[tuple[Any, str]] = []

    @classmethod
    def register_preset(cls, name: str, rules: dict[str, Any]) -> None:
        """Register or override a named control preset for this controller class."""
        cls.CONTROL_PRESETS[str(name).strip().lower()] = dict(rules)

    def set_preset(self, preset_name: str) -> None:
        key = str(preset_name).strip().lower()
        if key in self.CONTROL_PRESETS:
            self.preset = key
            self.rules = dict(self.CONTROL_PRESETS[key])
        elif self.DEFAULT_PRESET in self.CONTROL_PRESETS:
            self.preset = self.DEFAULT_PRESET
            self.rules = dict(self.CONTROL_PRESETS[self.DEFAULT_PRESET])
        else:
            self.preset = key
            self.rules = {}

    def set_bindings(self, custom: dict[str, tuple[str, ...] | list[str] | str]) -> None:
        for action, keys in custom.items():
            if isinstance(keys, str):
                self.bindings[str(action)] = (keys.lower(),)
            else:
                self.bindings[str(action)] = tuple(str(k).lower() for k in keys)

    def is_action_down(self, state: InputState, action: str) -> bool:
        return any(state.is_key_down(k) for k in self.bindings.get(action, ()))

    def is_action_just_pressed(self, state: InputState, action: str) -> bool:
        return any(state.is_key_just_pressed(k) for k in self.bindings.get(action, ()))

    def is_action_just_released(self, state: InputState, action: str) -> bool:
        return any(state.is_key_just_released(k) for k in self.bindings.get(action, ()))

    def possess(
        self,
        world: Any,
        target: Any,
        *,
        preset: str | None = None,
        attach_camera: bool = True,
    ) -> None:
        """Take direct control over `target` entity, pushing previous actor onto stack."""
        if target is None or getattr(target, 'destroyed', False):
            return
        if self.actor is not None and self.actor is not target:
            self._possess_stack.append((self.actor, self.preset))
        self.actor = target
        if preset is not None:
            self.set_preset(preset)

        cam = getattr(world, 'active_camera', None)
        if attach_camera and cam is not None and hasattr(cam, 'attach'):
            cam.attach(target, snap=False)

    def unpossess(self, world: Any, *, fallback_preset: str = 'spectator') -> Any:
        """Release control of current entity and restore previous actor or fallback preset."""
        prev_actor = self.actor
        if self._possess_stack:
            restored, prev_preset = self._possess_stack.pop()
            self.actor = restored
            self.set_preset(prev_preset)
        else:
            self.actor = None
            self.set_preset(fallback_preset)

        cam = getattr(world, 'active_camera', None)
        if cam is not None:
            if self.actor is not None and hasattr(cam, 'attach'):
                cam.attach(self.actor, snap=False)
            elif hasattr(cam, 'set_mode'):
                cam.set_mode('free')
        return prev_actor

    def reset(self) -> None:
        """Reset transient input buffers/timers (override in subclasses)."""

    def update(self, dt: float, world: Any, state: InputState, actor: Any = None, **kwargs: Any) -> None:
        raise NotImplementedError


class CompositeInputController(BaseInputController):
    """Combines multiple input controllers (e.g. keyboard grid + mouse board pointer)."""

    def __init__(self, controllers: list[BaseInputController] | tuple[BaseInputController, ...] = ()) -> None:
        super().__init__()
        self.controllers: list[BaseInputController] = list(controllers)

    def add(self, controller: BaseInputController) -> None:
        self.controllers.append(controller)

    def reset(self) -> None:
        for ctrl in self.controllers:
            ctrl.reset()

    def update(self, dt: float, world: Any, state: InputState, actor: Any = None, **kwargs: Any) -> None:
        if not self.enabled:
            return
        for ctrl in self.controllers:
            if ctrl.enabled:
                ctrl.update(dt, world, state, actor=actor, **kwargs)
