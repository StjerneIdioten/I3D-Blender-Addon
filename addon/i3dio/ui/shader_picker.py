from __future__ import annotations

from pathlib import Path

import bpy
from bpy.types import Panel

from .. import __package__ as base_package
from ..i3d_attributes.material import I3DMaterialShader, I3DShaderTexture
from ..i3d_attributes.resolve import make_value_reader, requirements_met
from ..shaders.manager import SHADER_DEFAULT
from ..shaders.migration import detect_fs_version
from ..shaders.registry import get_shader_dict
from ..utility import get_fs_data_path
from .helper_functions import humanize_template, i3d_property
from .material_templates import TEMPLATES_GROUP_NAMES


class I3D_IO_PT_material_shader(Panel):
    bl_space_type = 'PROPERTIES'
    bl_region_type = 'WINDOW'
    bl_label = "I3D Material & Shader Settings"
    bl_context = 'material'

    @classmethod
    def poll(cls, context):
        return context.material

    def draw(self, context):
        layout = self.layout
        layout.use_property_split = False
        layout.use_property_decorate = False
        material = context.material
        i3d_attributes = material.i3d_attributes
        data_path = get_fs_data_path()
        game_version = detect_fs_version(data_path) or ""

        if game_version == "25":
            layout.operator('i3dio.create_material_from_template_popup')  # TODO: Find a more suitable place for this

        main_props = layout.column(align=True)
        main_props.use_property_split = True
        read_value = make_value_reader(i3d_attributes, I3DMaterialShader.i3d_schema, owner=material)
        i3d_property(main_props, i3d_attributes, 'shading_rate', material, read_value=read_value)
        i3d_property(main_props, i3d_attributes, 'alpha_blending', material, read_value=read_value)
        box = layout.box()
        i3d_property(box, i3d_attributes, 'use_material_slot_name', material, read_value=read_value)
        i3d_property(
            box,
            i3d_attributes,
            'material_slot_name',
            material,
            read_value=read_value,
            text="Custom Name",
            placeholder=material.name,
        )

        layout.separator(type='LINE')

        row = layout.row(align=True)
        col = row.column(align=False)

        if not data_path or not Path(data_path).exists():
            box = col.box()
            box.label(text="No game data path set", icon='ERROR')
            layout.operator(
                'preferences.addon_show', text="Open Addon Preferences...", icon='PREFERENCES'
            ).module = base_package

        # Only "Valid" legacy key we care about is the "source" key, which is the old shader path
        if (
            game_version
            and i3d_attributes.shader_game_version != game_version
            and ('source' in i3d_attributes or i3d_attributes.shader_name != SHADER_DEFAULT)
        ):
            box = col.box()
            box.label(text="Old vehicleShader found:")
            if old_shader_source := i3d_attributes.get('source'):
                box.label(text=old_shader_source)
            else:
                box.label(text=i3d_attributes.shader_name)
            box.label(text="If you want to convert this shader to new format, run the operator")
            box.operator('i3dio.udim_to_mat_template', text="Convert to Material Template...")

        shaderdefault = i3d_attributes.shader_name == SHADER_DEFAULT
        row = col.row(align=True)
        row.prop(i3d_attributes, 'shader_name', placeholder="No Shader", icon='FILE_BLANK' if shaderdefault else 'FILE')
        row = row.row(align=True)
        row.enabled = any(folder.path for folder in context.scene.i3dio.custom_shader_folders)
        row.prop(i3d_attributes, 'use_custom_shaders', text="", icon='EVENT_C')
        col = col.column(align=True)
        col.enabled = i3d_attributes.shader_name != SHADER_DEFAULT
        col.prop(i3d_attributes, 'shader_variation_name', placeholder="None", icon='EVENT_V')

        if i3d_attributes.required_vertex_attributes:
            column = layout.column(align=True)
            column.separator(factor=2.5, type='LINE')
            column.label(text="Required Vertex Attributes:")
            row = column.row(align=True)
            for attr in i3d_attributes.required_vertex_attributes:
                row.label(text=attr.name, icon='DOT')
            column.separator(factor=2.5, type='LINE')

        if not shaderdefault:
            draw_shader_group_panels(layout, material)
            draw_refraction_attributes(layout, i3d_attributes)


def draw_shader_group_panel(
    layout: bpy.types.UILayout,
    idname: str,
    header_label: str,
    material: bpy.types.Material,
    params: list[str],
    textures: list[I3DShaderTexture],
) -> None:
    if params:
        param_header, param_panel = layout.panel(idname + "_params", default_closed=False)
        param_header.label(text=f"{header_label}Parameters")
        visualizer = any(a.module.endswith('.i3d_material_visualizer') for a in bpy.context.preferences.addons.values())
        if idname == 'shader_material_default':
            if visualizer:
                scene_mat = bpy.context.scene.i3d_material
                param_header.prop(scene_mat, "show_scratches", text="", icon='EVENT_S', toggle=True)
                param_header.prop(scene_mat, "show_dirt", text="", icon='EVENT_D', toggle=True)
                param_header.prop(scene_mat, "show_snow", text="", icon='EVENT_S', toggle=True)
                param_header.prop(scene_mat, "show_wetness", text="", icon='EVENT_W', toggle=True)
                param_header.separator(type='LINE')
                param_header.prop(scene_mat, "show_wetness_mask", text="", icon='EVENT_M', toggle=True)

        if idname == "shader_material_brandcolor":
            op = param_header.operator('i3dio.template_search_popup', text="", icon="EVENT_M", emboss=False)
            op.is_brand = False
            op.single_param = ""
            op = param_header.operator('i3dio.template_search_popup', text="", icon="EVENT_B", emboss=False)
            op.is_brand = True
            op.single_param = ""

            if visualizer:
                param_header.separator(type='LINE')
                if material.i3d_visualized:
                    param_header.operator('i3d_material_visualizer.sync_shader', text="", icon='EXPORT')
                    op = param_header.operator('i3d_material_visualizer.sync_shader', text="", icon='IMPORT')
                    op.direction = "NODES_TO_PROPS"
                param_header.prop(material, "i3d_visualized", text="", icon='MATERIAL', toggle=True)

        if not param_panel:
            return
        param_arrays = [material.i3d_attributes.shader_material_params[param] for param in params]
        max_param_length = max((len(arr) for arr in param_arrays), default=4)
        column = param_panel.column(align=False)
        for param in params:
            row = column.row(align=True)
            row.prop(material.i3d_attributes.shader_material_params, f'["{param}"]')
            if idname == "shader_material_brandcolor":
                op = row.operator('i3dio.template_search_popup', text="", icon="EVENT_B")
                op.is_brand = True
                op.single_param = param

                if visualizer:
                    if material.i3d_visualized:
                        row.separator(type='LINE')
                        op = row.operator('i3d_material_visualizer.sync_shader', text="", icon='EXPORT')
                        op.direction = "PROPS_TO_NODES"
                        op.single_param = param
                        op = row.operator('i3d_material_visualizer.sync_shader', text="", icon='IMPORT')
                        op.direction = "NODES_TO_PROPS"
                        op.single_param = param
            for _ in range(max_param_length - len(material.i3d_attributes.shader_material_params[param])):
                row.label(text="")  # pad with empty text to make everything align
    if textures:
        texture_header, texture_panel = layout.panel(idname + "_textures", default_closed=False)
        texture_header.label(text=f"{header_label}Textures")
        if not texture_panel:
            return
        column = texture_panel.column(align=False)
        for texture in textures:
            placeholder = texture.default_source if texture.default_source else 'Texture not assigned'
            column.row(align=True).prop(texture, 'source', text=texture.name, placeholder=placeholder)


def draw_shader_group_panels(layout: bpy.types.UILayout, material: bpy.types.Material) -> None:
    shader_dict = get_shader_dict(material.i3d_attributes.use_custom_shaders)
    shader_data = shader_dict.get(material.i3d_attributes.shader_name)
    if not shader_data:
        return  # No shader data found, nothing to draw
    lookup = shader_data.param_lookup

    params_by_template = {}
    for pname in material.i3d_attributes.shader_material_params.keys():
        if (param := lookup.get(pname)) is not None:
            params_by_template.setdefault(param.template, []).append(pname)
    textures_by_template = {}
    for texture in material.i3d_attributes.shader_material_textures:
        textures_by_template.setdefault(texture.template, []).append(texture)

    all_templates = set(params_by_template) | set(textures_by_template)
    all_templates = list(all_templates)
    priority_template = "brandColor"
    all_templates = [priority_template] + [t for t in all_templates if t != priority_template]

    single_template = len(all_templates) == 1
    for template in all_templates:
        params = params_by_template.get(template, [])
        textures = textures_by_template.get(template, [])
        friendly_name = TEMPLATES_GROUP_NAMES.get(template, humanize_template(template))
        group_label = "" if single_template else friendly_name + " "
        idname = f"shader_material_{template.lower()}"
        draw_shader_group_panel(layout, idname, group_label, material, params, textures)


def draw_refraction_attributes(layout: bpy.types.UILayout, i3d_attributes: I3DMaterialShader) -> None:
    material = i3d_attributes.id_data
    schema = I3DMaterialShader.i3d_schema
    read_value = make_value_reader(i3d_attributes, schema, owner=material)
    if not requirements_met('refraction_map', schema, read_value):
        return
    header, panel = layout.panel('i3d_material_refraction', default_closed=False)
    header.prop(i3d_attributes, 'refraction_map', text="")
    header.label(text="Refraction Map")
    if panel:
        panel.use_property_split = True
        i3d_property(panel, i3d_attributes, 'light_absorbance', material, read_value=read_value)
        i3d_property(panel, i3d_attributes, 'refraction_bump_scale', material, read_value=read_value)
        i3d_property(panel, i3d_attributes, 'refraction_with_ssr_data', material, read_value=read_value)


def register() -> None:
    bpy.utils.register_class(I3D_IO_PT_material_shader)


def unregister() -> None:
    bpy.utils.unregister_class(I3D_IO_PT_material_shader)
