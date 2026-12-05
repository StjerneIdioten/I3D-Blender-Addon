"""Stored material settings and declarative I3D material attributes."""

import bpy
from bpy.app.handlers import load_post
from bpy.props import BoolProperty, CollectionProperty, EnumProperty, FloatProperty, PointerProperty, StringProperty

from ..constants import I3D_MAX
from ..shaders.manager import SHADER_DEFAULT, ShaderManager
from ..shaders.migration import migrate_old_shader_format
from ..shaders.registry import get_shader_dict
from .schema import I3DSchema, exported, stored


class I3DRequiredVertexAttribute(bpy.types.PropertyGroup):
    name: StringProperty()


class I3DShaderTexture(bpy.types.PropertyGroup):
    name: StringProperty(default='Unnamed Texture')
    source: StringProperty(
        name='Texture source',
        description='Path to the texture',
        default='',
        subtype='FILE_PATH',
        options={'PATH_SUPPORTS_BLEND_RELATIVE'},
    )
    default_source: StringProperty()
    template: StringProperty()


class I3DShaderDynamicParams(bpy.types.PropertyGroup):
    """Dynamic container for shader parameter values (populated at runtime via id_properties)."""

    pass


class I3DShaderVariation(bpy.types.PropertyGroup):
    name: StringProperty(default=SHADER_DEFAULT)


def _shader_name_getter(self) -> str:
    return self.get('shader_name', SHADER_DEFAULT)


def _shader_name_setter(self, shader_name: str) -> None:
    if shader_name != self.get('shader_name', SHADER_DEFAULT):
        self['shader_name'] = shader_name
        ShaderManager(self.id_data).update_shader()


def _shader_name_search(self, _context, _search: str) -> list[str]:
    shader_dict = get_shader_dict(self.use_custom_shaders)
    return [name for name in shader_dict]


class MaterialProperties:
    shader_name = stored(
        StringProperty(
            name='Shader',
            description='The shader to use for this material',
            get=_shader_name_getter,
            set=_shader_name_setter,
            search=_shader_name_search,
        ),
    )
    use_material_slot_name = stored(
        BoolProperty(
            name="Enable Material Slot Name",
            description="If checked, this material will export a material slot name",
            default=False,
        ),
    )
    material_slot_name = stored(
        StringProperty(
            name="Material Slot Name", description="If left empty, the material name will be used instead", default=""
        ),
        requires=(use_material_slot_name.equals(True),),
    )
    alpha_blending = exported(
        BoolProperty(name="Alpha Blending", description="Enable alpha blending for this material", default=False),
        i3d_name='alphaBlending',
        i3d_default=False,
    )
    shading_rate = exported(
        EnumProperty(
            name="Shading Rate",
            description=(
                "Control the shading quality. Lower values (e.g. 1x1) give the highest quality, "
                "while higher values (e.g. 4x4) reduce shading detail"
            ),
            items=[
                ('1x1', '1x1', '1x1'),
                ('1x2', '1x2', '1x2'),
                ('2x1', '2x1', '2x1'),
                ('2x2', '2x2', '2x2'),
                ('2x4', '2x4', '2x4'),
                ('4x2', '4x2', '4x2'),
                ('4x4', '4x4', '4x4'),
            ],
            default='1x1',
        ),
        i3d_name='shadingRate',
        i3d_default='1x1',
    )
    refraction_map = stored(
        BoolProperty(
            name="Refraction Map",
            description="Enable refraction for this material (e.g., glass, water effects)",
            default=False,
        ),
        requires=(
            shader_name.one_of(
                "exhaustShader", "oceanShader", "precipitationShader", "puddleShader", "waterfallShader"
            ),
        ),
    )
    refraction_type = exported(
        EnumProperty(
            # Only planar exists; keep hidden until other types are supported.
            name="Refraction Type",
            description="Method used for refraction",
            items=[('planar', 'Planar', 'Planar refraction for flat surfaces')],
            default='planar',
            options={'HIDDEN'},
        ),
        i3d_name='type',
        i3d_default='planar',
        target='Refractionmap',
        requires=(refraction_map.equals(True),),
    )
    light_absorbance = exported(
        FloatProperty(
            name="Absorbance Coefficient",
            description="Amount of light absorbed when passing through the material (higher = darker look)",
            default=1.0,  # Game materials generally use 1.0, not the I3D default.
            min=0.0,
            max=I3D_MAX,
        ),
        i3d_name='coeff',
        i3d_default=0.0,
        target='Refractionmap',
        requires=(refraction_map.equals(True),),
    )
    refraction_bump_scale = exported(
        FloatProperty(
            name="Bump Scale",
            description="Intensity of the bump map distortion effect for refraction",
            default=0.1,  # Game materials generally use 0.1, not the I3D default.
            min=0.0,
            max=I3D_MAX,
        ),
        i3d_name='bumpScale',
        i3d_default=0.5,
        target='Refractionmap',
        requires=(refraction_map.equals(True),),
    )
    refraction_with_ssr_data = exported(
        BoolProperty(
            name="SSR Data",
            description="Enable Screen Space Reflections for refraction, for more realistic glass or water effects",
            default=False,
        ),
        i3d_name='withSSRData',
        i3d_default=False,
        target='Refractionmap',
        requires=(refraction_map.equals(True),),
    )


@I3DSchema.from_definitions(MaterialProperties).install
class I3DMaterialShader(bpy.types.PropertyGroup):
    shader_game_version: StringProperty(options={'HIDDEN'})  # Used for migrating shaders between game versions

    def _custom_shaders_update(self, _context) -> None:
        self['shader_name'] = SHADER_DEFAULT
        ShaderManager(self.id_data).update_shader()

    use_custom_shaders: BoolProperty(
        name='Use Custom Shaders',
        description='Enable to use custom shaders instead of game shaders',
        default=False,
        update=_custom_shaders_update,
    )

    def _variation_getter(self) -> str:
        return self.get('shader_variation_name', SHADER_DEFAULT)

    def _variation_setter(self, variation_name: str) -> None:
        if variation_name == self.get('shader_variation_name', SHADER_DEFAULT):
            return  # No change, return to avoid RecursionError
        if variation_name in [v.name for v in self.shader_variations] or variation_name == SHADER_DEFAULT:
            self['shader_variation_name'] = variation_name
            ShaderManager(self.id_data).update_variation(variation_name)
            return
        self['shader_variation_name'] = SHADER_DEFAULT
        ShaderManager(self.id_data).update_variation(SHADER_DEFAULT)

    def _shader_variation_name_search(self, _context, _search: str) -> list[str]:
        return [variation.name for variation in self.shader_variations]

    shader_variation_name: StringProperty(
        name="Variation",
        description="The selected variation for the current shader",
        get=_variation_getter,
        set=_variation_setter,
        search=_shader_variation_name_search,
    )
    shader_variations: CollectionProperty(type=I3DShaderVariation)

    shader_material_params: PointerProperty(type=I3DShaderDynamicParams)
    shader_material_textures: CollectionProperty(type=I3DShaderTexture)
    required_vertex_attributes: CollectionProperty(type=I3DRequiredVertexAttribute)


_CLASSES = (
    I3DRequiredVertexAttribute,
    I3DShaderTexture,
    I3DShaderDynamicParams,
    I3DShaderVariation,
    I3DMaterialShader,
)
_register, _unregister = bpy.utils.register_classes_factory(_CLASSES)


def register() -> None:
    _register()
    bpy.types.Material.i3d_attributes = PointerProperty(type=I3DMaterialShader)
    load_post.append(migrate_old_shader_format)


def unregister() -> None:
    load_post.remove(migrate_old_shader_format)
    del bpy.types.Material.i3d_attributes
    _unregister()
