from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from graphic_kit.g3d.m3d.model import Model
from graphic_kit.shaders.shader import ShaderAsset
from graphic_kit.textures.texture import Texture

from ..asset_cache import AssetCache, CacheScope
from ..asset_entry import AssetEntry, AssetOrigin, GeneratorSpec
from ..io.media_asset_io import MediaAssetIO

ModelGeneratorFn = Callable[..., Model]
TextureLoaderFn = Callable[..., Texture | None]
BundleLoaderFn = Callable[..., dict[str, Any]]

class Scene3DStore:
    """Manages 3D models, procedural 3D generators, skeletal animations, and 2D/3D shaders."""

    def __init__(
        self,
        media: MediaAssetIO,
        cache: AssetCache,
        *,
        load_texture_fn: TextureLoaderFn | None = None,
        load_bundle_fn: BundleLoaderFn | None = None,
        default_3d_shader: str = 'lit',
        default_2d_shader: str = 'default_2d',
    ) -> None:
        self.media = media
        self.cache = cache
        self._load_texture_fn = load_texture_fn
        self._load_bundle_fn = load_bundle_fn
        self._generators: dict[str, ModelGeneratorFn] = {}

        self.default_3d_shader: str = default_3d_shader
        self.default_2d_shader: str = default_2d_shader

    # ------------------------------------------------------------------ #
    #  Configuration & Procedural Generators
    # ------------------------------------------------------------------ #

    def configure_default_shaders(
        self,
        *,
        shader_3d: str | None = None,
        shader_2d: str | None = None,
    ) -> None:
        """Configure fallback shader names located in `assets/shaders/`."""
        if shader_3d is not None:
            self.default_3d_shader = shader_3d
        if shader_2d is not None:
            self.default_2d_shader = shader_2d

    def register_generator(self, algorithm: str, fn: ModelGeneratorFn) -> None:
        """Register a procedural 3D model builder (e.g. grass, foliage, terrain from `graphic_kit`)."""
        self._generators[algorithm.strip()] = fn

    def generate_model(
        self,
        algorithm: str,
        *,
        name: str | None = None,
        scope: CacheScope = CacheScope.LOCAL,
        context_sensitive: bool = False,
        force: bool = False,
        **params: Any,
    ) -> Model:
        """Generate (or retrieve cached) procedural 3D Model using `GeneratorSpec`."""
        algo = algorithm.strip()
        spec = GeneratorSpec(
            algorithm=algo,
            params=dict(params),
            context_sensitive=context_sensitive,
        )
        canonical = spec.cache_key()
        lookup_key = name.strip() if name else canonical

        if not force:
            cached = self.cache.get('models', lookup_key) or self.cache.get('models', canonical)
            if cached is not None:
                return cached.value

        gen_fn = self._generators.get(algo)
        if gen_fn is None:
            raise KeyError(f'3D model generator {algo!r} is not registered.')

        model = gen_fn(**params)
        if name:
            model.name = name

        aliases = tuple(dict.fromkeys(a for a in (lookup_key, canonical, f'gen:{algo}') if a))
        self.cache.put(
            AssetEntry(
                kind='models',
                origin=AssetOrigin.PROCEDURAL,
                value=model,
                aliases=aliases,
                generator=spec,
            ),
            scope=scope,
            allow_ambiguous=True,
        )
        return model

    # ------------------------------------------------------------------ #
    #  3D Models & Skeletal Animations
    # ------------------------------------------------------------------ #

    def load_model_bundle(
        self,
        target: str | Path,
        scope: CacheScope = CacheScope.LOCAL,
        force: bool = False,
    ) -> Any:
        if self._load_bundle_fn is None:
            raise RuntimeError('Bundle loader callback is not configured on Scene3DStore.')

        key = str(target).strip()
        if not force:
            cached = self.cache.get('models', key)
            if cached is not None:
                return cached.value

        parsed = self._load_bundle_fn(target, scope=scope, force=force)
        models_bucket = parsed.get('models', {})
        if key in models_bucket:
            return models_bucket[key]
        stem = Path(key).stem
        if stem in models_bucket:
            return models_bucket[stem]
        if models_bucket:
            return next(iter(models_bucket.values()))
        raise FileNotFoundError(f'No model entries found in bundle {target!r}.')

    def load_model(
        self,
        target: str | Path,
        *,
        flip_v: bool = True,
        auto_bounds: bool = True,
        load_lods: bool = True,
        lod_distances: tuple[float, ...] = (15.0, 35.0, 70.0),
        max_draw_distance: float | None = None,
        scope: CacheScope = CacheScope.LOCAL,
        force: bool = False,
    ) -> Model:
        """Load and cache a 3D Model via `MediaAssetIO`."""
        key = str(target).strip()
        if not force:
            cached = self.cache.get('models', key)
            if cached is not None:
                return cached.value

        tex_loader = (
            (lambda t: self._load_texture_fn(t, scope=scope, force=force))
            if self._load_texture_fn is not None
            else None
        )

        model, resolved_path = self.media.load_model(
            target,
            flip_v=flip_v,
            auto_bounds=auto_bounds,
            load_lods=load_lods,
            lod_distances=lod_distances,
            max_draw_distance=max_draw_distance,
            texture_loader=tex_loader,
        )

        aliases = tuple(dict.fromkeys((key, resolved_path.stem, str(resolved_path))))
        self.cache.put(
            AssetEntry(
                kind='models',
                origin=AssetOrigin.FILE,
                value=model,
                aliases=aliases,
                source_path=resolved_path,
            ),
            scope=scope,
            allow_ambiguous=True,
        )
        return model

    def load_animation3d(
        self,
        target: str | Path,
        *,
        scope: CacheScope = CacheScope.LOCAL,
        force: bool = False,
    ) -> dict[str, Any]:
        """Load and cache 3D skeletal animation clips from `animations3d/`."""
        key = str(target).strip()
        if not force:
            cached = self.cache.get('animations3d', key)
            if cached is not None:
                return cached.value

        clips, resolved_path = self.media.load_animation3d(target)

        aliases = tuple(dict.fromkeys((key, resolved_path.stem, str(resolved_path))))
        self.cache.put(
            AssetEntry(
                kind='animations3d',
                origin=AssetOrigin.FILE,
                value=clips,
                aliases=aliases,
                source_path=resolved_path,
            ),
            scope=scope,
            allow_ambiguous=True,
        )
        return clips

    # ------------------------------------------------------------------ #
    #  Shaders (2D & 3D with Cached Default Stage Fallbacks)
    # ------------------------------------------------------------------ #

    def _get_default_shader(self, *, is_2d: bool) -> ShaderAsset | None:
        """Lazily load and cache the base 3D (`lit`) or 2D shader once in SHARED cache."""
        base_name = self.default_2d_shader if is_2d else self.default_3d_shader
        if not base_name:
            return None

        cache_key = f'__default_shader_{"2d" if is_2d else "3d"}__:{base_name}'
        cached = self.cache.get('shaders', cache_key) or self.cache.get('shaders', base_name)
        if cached is not None:
            return cached.value

        try:
            shader, resolved_path = self.media.load_shader(base_name)
        except FileNotFoundError:
            return None

        self.cache.put(
            AssetEntry(
                kind='shaders',
                origin=AssetOrigin.FILE,
                value=shader,
                aliases=tuple(dict.fromkeys((cache_key, base_name, shader.name))),
                source_path=resolved_path,
            ),
            scope=CacheScope.SHARED,
            allow_ambiguous=True,
        )
        return shader

    def warmup_default_shaders(self) -> None:
        """Eagerly preload both 3D and 2D default shaders into memory."""
        self._get_default_shader(is_2d=False)
        self._get_default_shader(is_2d=True)

    def load_shader(
        self,
        target: str | Path,
        *,
        is_2d: bool = False,
        scope: CacheScope = CacheScope.SHARED,
        force: bool = False,
    ) -> ShaderAsset:
        """Load and cache a ShaderAsset, falling back to cached 3D (`lit`) or 2D stage sources."""
        key = str(target).strip()
        mode_prefix = 'shader2d' if is_2d else 'shader3d'
        scoped_key = f'{mode_prefix}:{key}'

        if not force:
            cached = self.cache.get('shaders', scoped_key) or self.cache.get('shaders', key)
            if cached is not None:
                return cached.value

        base_shader = self._get_default_shader(is_2d=is_2d)
        shader, resolved_path = self.media.load_shader(
            target,
            default_vertex=base_shader.vertex_source if base_shader is not None else None,
            default_fragment=base_shader.fragment_source if base_shader is not None else None,
        )

        aliases = tuple(
            dict.fromkeys((
                scoped_key,
                key,
                shader.name,
                resolved_path.stem,
                str(resolved_path),
            ))
        )
        self.cache.put(
            AssetEntry(
                kind='shaders',
                origin=AssetOrigin.FILE,
                value=shader,
                aliases=aliases,
                source_path=resolved_path,
            ),
            scope=scope,
            allow_ambiguous=True,
        )
        return shader

    def load_shader3d(
        self,
        target: str | Path,
        *,
        scope: CacheScope = CacheScope.SHARED,
        force: bool = False,
    ) -> ShaderAsset:
        """Load a 3D shader using default 3D (`lit`) vertex/fragment fallbacks when omitted."""
        return self.load_shader(target, is_2d=False, scope=scope, force=force)

    def load_shader2d(
        self,
        target: str | Path,
        *,
        scope: CacheScope = CacheScope.SHARED,
        force: bool = False,
    ) -> ShaderAsset:
        """Load a 2D shader using default 2D vertex/fragment fallbacks when omitted."""
        return self.load_shader(target, is_2d=True, scope=scope, force=force)

__all__ = [
    'Scene3DStore',
]
