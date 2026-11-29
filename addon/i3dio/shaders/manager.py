from __future__ import annotations

from typing import TYPE_CHECKING

from .migration import detect_fs_version
from .parser import ShaderParameter, ShaderTexture
from .registry import get_shader_dict

if TYPE_CHECKING:
    import bpy


SHADER_DEFAULT = ''


def _clone_shader_texture(tex: bpy.types.PropertyGroup) -> dict:
    return {k: getattr(tex, k) for k in ('name', 'source', 'default_source')}


class ShaderManager:
    """Manages synchronization of material attributes with parsed shader data."""

    def __init__(self, material: bpy.types.Material) -> None:
        self.attributes = material.i3d_attributes
        self.shader_dict = get_shader_dict(self.attributes.use_custom_shaders)
        self.dynamic_params = self.attributes.shader_material_params
        self.cached_textures = {t.name: _clone_shader_texture(t) for t in self.attributes.shader_material_textures}
        self.shader = self.shader_dict.get(self.attributes.shader_name, None)

    def clear_shader_data(self, clear_all: bool = False) -> None:
        self.attributes.shader_material_textures.clear()
        self.attributes.required_vertex_attributes.clear()
        if clear_all:
            self._cleanup_unused_params(set())  # When clearing all, remove all params
            self.attributes.shader_variation_name = SHADER_DEFAULT
            self.attributes.shader_variations.clear()

    def _add_shader_groups(self, group_names: list[str]) -> set[str]:
        """Adds parameters and textures from the specified groups. Returns used param names."""
        used_params = set()
        for group in group_names:
            for param in self.shader.parameters.get(group, []):
                self.add_shader_parameter(param)
                used_params.add(param.name)
            for texture in self.shader.textures.get(group, []):
                self.add_shader_texture(texture)
        for attr_name, attr_group in self.shader.vertex_attributes.items():
            if attr_group in group_names:
                self.attributes.required_vertex_attributes.add().name = attr_name
        return used_params

    def _cleanup_unused_params(self, used_params: set[str]) -> None:
        """Remove any params not in the current used set."""
        for param in list(self.dynamic_params.keys()):  # Use list to avoid runtime error
            if param not in used_params:
                del self.dynamic_params[param]

    def update_shader(self) -> None:
        self.clear_shader_data(clear_all=True)
        attr = self.attributes
        if not self.shader:
            attr.shader_name = SHADER_DEFAULT  # Set to default to prevent errors in panels
            return
        attr.shader_game_version = "" if attr.use_custom_shaders else detect_fs_version(str(self.shader.path)) or ""

        for variation in self.shader.variations:  # Add all variations to the collection
            attr.shader_variations.add().name = variation
        self._add_shader_groups(['base'])  # Always add the base group (default for all shaders)

    def update_variation(self, shader_variation_name: str) -> None:
        self.clear_shader_data()
        if not self.shader:
            self.attributes.shader_variation_name = SHADER_DEFAULT
            return
        groups = self.shader.variations.get(shader_variation_name) or ['base']
        used_params = self._add_shader_groups(groups)
        self._cleanup_unused_params(used_params)

    def add_shader_parameter(self, parameter: ShaderParameter) -> None:
        if parameter.name not in self.dynamic_params:  # Preserve existing param value when switching shader variations
            self.dynamic_params[parameter.name] = parameter.default_value
            ui = self.dynamic_params.id_properties_ui(parameter.name)
            ui.clear()
            ui.update(
                default=parameter.default_value,
                min=parameter.min_value,
                max=parameter.max_value,
                description=parameter.description,
            )

    def add_shader_texture(self, texture: ShaderTexture) -> None:
        new_texture = self.attributes.shader_material_textures.add()
        new_texture.name = texture.name
        new_texture.default_source = texture.default_file
        new_texture.template = texture.template
        if (cached := self.cached_textures.get(new_texture.name)) and cached['source'] != new_texture.default_source:
            new_texture.source = cached['source']
