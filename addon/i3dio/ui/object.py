import bpy
from bl_operators.presets import AddPresetBase
from bpy.app.handlers import load_post, persistent
from bpy.props import (
    BoolProperty,
    CollectionProperty,
    EnumProperty,
    IntProperty,
    PointerProperty,
    StringProperty,
)
from bpy.types import Operator, Panel

from ..i3d_attributes.mesh import I3DNodeShapeAttributes
from ..i3d_attributes.object import I3DNodeObjectAttributes
from ..i3d_attributes.resolve import make_value_reader, requirements_met
from . import light, presets
from .helper_functions import bit_mask_property, i3d_property

classes = []


def register(cls):
    classes.append(cls)
    return cls


@register
class I3DMergeGroup(bpy.types.PropertyGroup):
    name: StringProperty(name='Merge Group Name', description='The name of the merge group', default='MergeGroup')

    root: PointerProperty(
        name="Merge Group Root Object",
        description="The object acting as the root for the merge group",
        type=bpy.types.Object,
    )


@register
class I3DMergeChildren(bpy.types.PropertyGroup):
    enabled: BoolProperty(
        name="Enable Merge Children",
        description=(
            "Marks this object as the Merge Children Root, defining the group of child objects to be merged. "
            "Only the child meshes will be included in the final merged Shape. "
            "The root object's mesh data (vertices, triangles, materials, etc.) will NOT be exported, "
            "but its shape attributes (e.g., cast shadows) and object attributes will still be used."
        ),
        default=False,
    )
    apply_transforms: bpy.props.BoolProperty(
        name="Apply Transforms",
        description=(
            "Controls whether child meshes apply their transforms before merging. "
            "When enabled, each child mesh keeps its relative position, rotation, and scale. "
            "When disabled, all child meshes are transformed to match the root object's location and orientation, "
            "removing their individual offsets."
        ),
        default=False,
    )
    interpolation_steps: bpy.props.IntProperty(
        name="Interpolation Steps",
        description=(
            "Sets the number of interpolation steps for smoother transitions in shaders. "
            "This affects effects like motion paths that use array textures. "
            "Ensure the corresponding texture supports the same step count to prevent animation misalignment."
        ),
        default=1,
        min=1,
        max=10,
    )
    reverse_order: bpy.props.BoolProperty(
        name="Reverse Order",
        description=(
            "If enabled, child objects are processed in reverse order based on their appearance in the outliner. "
            "This affects the assignment of generic values used in shaders, "
            "which can influence rendering order or animation sequences."
        ),
        default=False,
    )


@register
class I3DMotionPathArray(bpy.types.PropertyGroup):
    enabled: BoolProperty(
        name="Enable Motion Path Array",
        description=(
            "Enable to export a Motion Path Array texture for this object and its children.\n"
            "Only objects with this enabled will be exported as Motion Path Arrays"
        ),
        default=False,
    )
    filepath: StringProperty(
        name="Texture Filepath",
        description="File path to save the generated Motion Path Array texture (DDS)",
        default='',
        subtype='FILE_PATH',
        options={'PATH_SUPPORTS_BLEND_RELATIVE'},
    )
    use_geometry_nodes: BoolProperty(
        name="Use Geometry Nodes",
        description=(
            "Enable to generate the motion path array from a geometry nodes setup "
            "instead of using child objects in the scene."
        ),
        default=False,
    )
    is_cyclic: BoolProperty(
        name="Cyclic Path",
        description=(
            "Enable for tracks or chains that form a closed loop.\n"
            "Disable for open-ended paths (e.g. effects). This prevents flipping in motion path arrays."
        ),
        default=False,
    )
    include_position: BoolProperty(
        name="Include Position", description="Include object positions (XYZ) in the exported texture", default=True
    )
    include_rotation: BoolProperty(
        name="Include Rotation",
        description="Include object rotation (quaternion XYZW) in the exported texture",
        default=True,
    )
    include_scale: BoolProperty(
        name="Include Scale", description="Include object scales (XYZ) in the exported texture", default=False
    )
    hide_first_and_last: BoolProperty(
        name="Hide First and Last",
        description=(
            "Set the first and last child's visibility (position.w) to 0 in the texture.\n"
            "This hides the endpoints in the shader. Useful for effect arrays to avoid visible end caps"
        ),
        default=False,
    )


@register
class I3DMappingData(bpy.types.PropertyGroup):
    is_mapped: BoolProperty(
        name="Add to mapping",
        description="If checked this object will be mapped to the i3d mapping of the xml file",
        default=False,
    )

    mapping_name: StringProperty(
        name="Alternative Name",
        description="If this is left empty the name of the object itself will be used",
        default='',
    )


@register
class I3DReferenceData(bpy.types.PropertyGroup):
    path: StringProperty(
        name="Reference Path",
        description="The path to the .i3d file you want to reference",
        default='',
        subtype='FILE_PATH',
        options={'PATH_SUPPORTS_BLEND_RELATIVE'},
    )
    runtime_loaded: BoolProperty(
        name="Runtime Loaded",
        description=(
            "If enabled, the referenced I3D file will be loaded in-game at runtime. "
            "Disable for objects managed by XML (e.g. lights) or if you only want to preview in Giants Editor. "
            "Most references should NOT be runtime loaded."
        ),
        default=False,  # Default in GE is True, but for most use cases False makes more sense
    )
    child_path: StringProperty(
        name="Child Path",
        description=(
            "Selects which root node or sub-node to load from the referenced I3D. "
            "e.g. '0>' for the first root node, '1>' for the second. If left empty and the file has multiple "
            "root nodes, you'll get a warning, but the first node ('0>') will be used by default in Giants Editor."
        ),
        default='',
    )


SPLIT_TYPE_PRESETS = {
    "Spruce": {'split_type': 1, 'support_wood_harvester': True},
    "Pine": {'split_type': 2, 'support_wood_harvester': True},
    "Larch": {'split_type': 3, 'support_wood_harvester': True},
    "Birch": {'split_type': 4, 'support_wood_harvester': False},
    "Beech": {'split_type': 5, 'support_wood_harvester': False},
    "Maple": {'split_type': 6, 'support_wood_harvester': False},
    "Oak": {'split_type': 7, 'support_wood_harvester': False},
    "Ash": {'split_type': 8, 'support_wood_harvester': False},
    "Locust": {'split_type': 9, 'support_wood_harvester': False},
    "Mahogany": {'split_type': 10, 'support_wood_harvester': False},
    "Poplar": {'split_type': 11, 'support_wood_harvester': False},
    "American Elm": {'split_type': 12, 'support_wood_harvester': False},
    "Cypress": {'split_type': 13, 'support_wood_harvester': False},
    "Downy Serviceberry": {'split_type': 14, 'support_wood_harvester': False},
    "Pagoda Dogwood": {'split_type': 15, 'support_wood_harvester': False},
    "Shagbark Hickory": {'split_type': 16, 'support_wood_harvester': False},
    "Stone Pine": {'split_type': 17, 'support_wood_harvester': False},
    "Willow": {'split_type': 18, 'support_wood_harvester': False},
    "Olive Tree": {'split_type': 19, 'support_wood_harvester': False},
}


@register
class I3D_IO_OT_set_split_type_preset(bpy.types.Operator):
    bl_idname = 'i3dio.set_split_type_preset'
    bl_label = 'Set Split Type Preset'
    bl_options = {'INTERNAL'}
    preset: StringProperty()

    @classmethod
    def description(cls, _context, properties):
        preset = SPLIT_TYPE_PRESETS.get(properties.preset, {})
        support_harvester = preset.get('support_wood_harvester', False)
        return (
            f"Set the split type preset to {properties.preset}.\n"
            f"Supports wood harvester: {'Yes' if support_harvester else 'No'}"
        )

    def execute(self, context):
        i3d_attributes = context.object.i3d_attributes
        if self.preset == "Default":
            i3d_attributes.split_type = i3d_attributes.bl_rna.properties['split_type'].default
            return {'FINISHED'}
        preset = SPLIT_TYPE_PRESETS.get(self.preset, {})
        i3d_attributes.split_type = preset['split_type']
        return {'FINISHED'}


@register
class I3D_IO_MT_split_type_presets(bpy.types.Menu):
    bl_idname = 'I3D_IO_MT_split_type_presets'
    bl_label = 'Split Type Presets'

    def draw(self, _context):
        layout = self.layout
        grid = layout.grid_flow(columns=2, even_columns=True, even_rows=True)
        for preset in list(SPLIT_TYPE_PRESETS.keys()):
            grid.operator(I3D_IO_OT_set_split_type_preset.bl_idname, text=preset).preset = preset

        layout.separator()
        layout.operator(I3D_IO_OT_set_split_type_preset.bl_idname, text="Default").preset = "Default"


@register
class I3D_IO_PT_object_attributes(Panel):
    bl_space_type = 'PROPERTIES'
    bl_region_type = 'WINDOW'
    bl_label = "I3D Object Attributes"
    bl_context = 'object'

    @classmethod
    def poll(cls, context):
        return context.object is not None

    def draw_header_preset(self, context):
        if context.object.type in ['EMPTY', 'LIGHT', 'MESH']:
            I3D_IO_PT_Object_Presets.draw_panel_header(self.layout)

    def draw(self, context):
        layout = self.layout
        layout.use_property_split = True
        layout.use_property_decorate = False
        obj = context.object
        i3d_attributes = obj.i3d_attributes

        draw_i3d_mapping_box(layout, obj.i3d_mapping)

        i3d_property(layout, i3d_attributes, 'locked_group', obj)
        i3d_property(layout, i3d_attributes, 'visibility', obj)
        i3d_property(layout, i3d_attributes, 'clip_distance', obj)
        i3d_property(layout, i3d_attributes, 'min_clip_distance', obj)
        bit_mask_property(layout, i3d_attributes, 'object_mask', obj, layout_mode='VERTICAL', dialog_width=1000)

        layout.separator(type='LINE')
        box = layout.box()
        box.label(text="Exporter Specific:")
        box.prop(i3d_attributes, 'exclude_from_export')
        if obj.type == 'ARMATURE':
            box.prop(i3d_attributes, 'collapse_armature')
        layout.separator(type='LINE')

        if obj.type == 'EMPTY':
            draw_level_of_detail_attributes(layout, obj, i3d_attributes)
            draw_reference_file_attributes(layout, obj.i3d_reference)
            draw_joint_attributes(layout, i3d_attributes)

        elif obj.type == 'MESH':
            draw_rigid_body_attributes(layout, i3d_attributes)
            draw_merge_children_attributes(layout, obj.i3d_merge_children)
            draw_merge_group_attributes(layout, context)

        if obj.type in {'MESH', 'EMPTY'}:
            # Only make it accessible for types that actually make sense
            draw_motion_path_array_attrs(layout, obj.i3d_motion_path_array)
        draw_visibility_condition_attributes(layout, i3d_attributes)


def draw_rigid_body_attributes(layout: bpy.types.UILayout, i3d_attributes: bpy.types.PropertyGroup) -> None:
    obj = i3d_attributes.id_data
    schema = I3DNodeObjectAttributes.i3d_schema
    read_value = make_value_reader(i3d_attributes, schema, owner=obj)
    header, panel = layout.panel('i3d_rigid_body_panel', default_closed=False)
    header.label(text="Rigidbody")
    if panel:
        i3d_property(panel, i3d_attributes, 'rigid_body_type', obj, read_value=read_value)
        if not requirements_met('collision', schema, read_value):
            return

        for prop in ('compound', 'collision', 'trigger'):
            i3d_property(panel, i3d_attributes, prop, obj, read_value=read_value)

        col_filter_header, col_filter_panel = panel.panel('i3d_collision_filter', default_closed=False)
        col_filter_header.label(text="Collision Filter")
        if col_filter_panel:
            i3d_property(
                col_filter_panel,
                i3d_attributes,
                'collision_preset_name',
                obj,
                read_value=read_value,
                text="Preset",
                icon='PRESET',
            )
            for prop in ('collision_filter_group', 'collision_filter_mask'):
                bit_mask_property(
                    col_filter_panel,
                    i3d_attributes,
                    prop,
                    obj,
                    read_value=read_value,
                    layout_mode='VERTICAL',
                    dialog_width=890,
                )

        for prop in (
            'restitution',
            'static_friction',
            'dynamic_friction',
            'linear_damping',
            'angular_damping',
            'density',
            'solver_iteration_count',
        ):
            i3d_property(panel, i3d_attributes, prop, obj, read_value=read_value)

        header, panel = panel.panel('i3d_split_type_panel', default_closed=True)
        header.label(text="Split Type")
        header.emboss = 'NONE'
        header.menu(I3D_IO_MT_split_type_presets.bl_idname, icon='PRESET', text="")
        header.enabled = requirements_met('split_type', schema, read_value)
        if panel:
            panel.use_property_split = False
            i3d_property(panel, i3d_attributes, 'split_type', obj, read_value=read_value)
            col = panel.column(align=True)
            grid_split_uvs = col.grid_flow(row_major=True, columns=2, align=True)
            for index, label in enumerate(('Min U', 'Min V', 'Max U', 'Max V')):
                i3d_property(
                    grid_split_uvs, i3d_attributes, 'split_uvs', obj, read_value=read_value, index=index, text=label
                )
            i3d_property(col, i3d_attributes, 'split_uvs', obj, read_value=read_value, index=4, text="UV World Scale")


def draw_visibility_condition_attributes(layout: bpy.types.UILayout, i3d_attributes: bpy.types.PropertyGroup) -> None:
    props = (
        'minute_of_day_start',
        'minute_of_day_end',
        'day_of_year_start',
        'day_of_year_end',
        'weather_required_mask',
        'weather_prevent_mask',
        'viewer_spaciality_required_mask',
        'viewer_spaciality_prevent_mask',
        'render_invisible',
        'visible_shader_parameter',
    )
    obj = i3d_attributes.id_data
    read_value = make_value_reader(i3d_attributes, I3DNodeObjectAttributes.i3d_schema, owner=obj)
    header, panel = layout.panel('i3d_visibility_condition_panel', default_closed=True)
    header.use_property_split = False
    header.prop(i3d_attributes, 'use_parent', text="")
    header.label(text="Visibility Condition")
    if panel:
        panel.use_property_split = True
        for prop in props:
            if prop.endswith('_mask'):
                bit_mask_property(
                    panel,
                    i3d_attributes,
                    prop,
                    obj,
                    read_value=read_value,
                    layout_mode='VERTICAL',
                    dialog_width=375 if prop.startswith('weather_') else 677,
                )
            else:
                i3d_property(panel, i3d_attributes, prop, obj, read_value=read_value)


def draw_joint_attributes(layout: bpy.types.UILayout, i3d_attributes: bpy.types.PropertyGroup) -> None:
    props = (
        'projection',
        'projection_distance',
        'projection_angle',
        'x_axis_drive',
        'y_axis_drive',
        'z_axis_drive',
        'drive_position',
        'drive_force_limit',
        'drive_spring',
        'drive_damping',
        'breakable_joint',
        'joint_break_force',
        'joint_break_torque',
    )
    obj = i3d_attributes.id_data
    read_value = make_value_reader(i3d_attributes, I3DNodeObjectAttributes.i3d_schema, owner=obj)
    header, panel = layout.panel('i3d_joint_panel', default_closed=True)
    header.use_property_split = False
    header.prop(i3d_attributes, 'joint', text="")
    header.label(text="Joint")
    if panel:
        for prop in props:
            i3d_property(panel, i3d_attributes, prop, obj, read_value=read_value)


def draw_level_of_detail_attributes(
    layout: bpy.types.UILayout, obj: bpy.types.Object, i3d_attributes: bpy.types.PropertyGroup
) -> None:
    header, panel = layout.panel('i3d_lod_panel', default_closed=True)
    header.label(text="Level of Detail (LOD)")
    if panel:
        for i in range(4):
            row = panel.row()
            row.enabled = i > 0 and len(obj.children) > i
            row.prop(i3d_attributes, 'lod_distances', index=i, text=f"Level {i}")

        panel.prop(i3d_attributes, 'lod_blending')


def draw_reference_file_attributes(layout: bpy.types.UILayout, i3d_reference: bpy.types.PropertyGroup) -> None:
    header, panel = layout.panel('i3d_reference_file_panel', default_closed=True)
    header.label(text="Reference File")
    if panel:
        panel.prop(i3d_reference, 'path')
        panel.prop(i3d_reference, 'runtime_loaded')
        panel.prop(i3d_reference, 'child_path', placeholder="0>")


def draw_merge_group_attributes(layout: bpy.types.UILayout, context: bpy.types.Context) -> None:
    obj = context.object
    header, panel = layout.panel('i3d_merge_group_panel', default_closed=False)
    header.label(text="Merge Group")
    if panel:
        panel.enabled = not obj.i3d_merge_children.enabled
        row = panel.row(align=True)
        row.operator('i3dio.choose_merge_group', text="", icon='DOWNARROW_HLT')

        merge_groups = context.scene.i3dio_merge_groups
        merge_group_index = obj.i3d_merge_group_index
        if merge_group_index == -1 or merge_group_index >= len(merge_groups):
            row.operator('i3dio.new_merge_group', text="New Merge Group", icon='ADD')
            if merge_group_index >= len(merge_groups):
                # Unset merge group index if out of range (e.g., after copy/paste between scenes)
                obj.property_unset('i3d_merge_group_index')
        else:
            merge_group = context.scene.i3dio_merge_groups[merge_group_index]
            row.prop(merge_group, "name", text="")
            row.operator('i3dio.select_merge_group_root', text="", icon="COLOR_RED")
            row.operator('i3dio.select_mg_objects', text="", icon='GROUP_VERTEX')
            row.operator('i3dio.new_merge_group', text="", icon='DUPLICATE')
            row.operator('i3dio.remove_from_merge_group', text="", icon='PANEL_CLOSE')


def draw_merge_children_attributes(layout: bpy.types.UILayout, i3d_merge_children: bpy.types.PropertyGroup) -> None:
    header, panel = layout.panel('i3d_merge_children_panel', default_closed=True)
    header.use_property_split = False
    header.prop(i3d_merge_children, 'enabled', text="")
    header.label(text="Merge Children")
    if panel:
        panel.enabled = i3d_merge_children.enabled
        panel.prop(i3d_merge_children, 'apply_transforms')
        panel.prop(i3d_merge_children, 'interpolation_steps')
        panel.prop(i3d_merge_children, 'reverse_order')


def draw_motion_path_array_attrs(layout: bpy.types.UILayout, i3d_motion_path_array: bpy.types.PropertyGroup) -> None:
    header, panel = layout.panel('i3d_motion_path_array_panel', default_closed=True)
    header.use_property_split = False
    header.prop(i3d_motion_path_array, 'enabled', text="")
    header.label(text="Motion Path Array")
    if panel:
        panel.enabled = i3d_motion_path_array.enabled
        panel.prop(i3d_motion_path_array, 'filepath')
        panel.prop(i3d_motion_path_array, 'use_geometry_nodes')
        if not i3d_motion_path_array.use_geometry_nodes:
            # Will be detected automatically from the splines used in the geometry nodes setup
            panel.prop(i3d_motion_path_array, 'is_cyclic')
        panel.prop(i3d_motion_path_array, 'hide_first_and_last')
        panel.prop(i3d_motion_path_array, 'include_position')
        panel.prop(i3d_motion_path_array, 'include_rotation')
        panel.prop(i3d_motion_path_array, 'include_scale')


def draw_i3d_mapping_box(layout: bpy.types.UILayout, i3d_mapping: bpy.types.PropertyGroup) -> None:
    box = layout.box()
    box.use_property_split = False
    row = box.row(align=True)
    row.alignment = 'CENTER'
    row.label(text="I3D Mapping")
    row = box.row(align=True)
    row.prop(i3d_mapping, 'is_mapped', text="Add to mapping")
    row = row.row(align=True)
    row.enabled = i3d_mapping.is_mapped
    row.prop(i3d_mapping, 'mapping_name', text="", placeholder="Custom Mapping Name")


@register
class I3D_IO_OT_choose_merge_group(bpy.types.Operator):
    bl_idname = "i3dio.choose_merge_group"
    bl_label = "Choose Merge Group"
    bl_description = "Choose a merge group to assign this object to"
    bl_options = {'INTERNAL', 'UNDO'}
    bl_property = "enum"

    def get_enum_options(self, context):
        merge_groups_item_list = sorted(
            [(str(idx), mg.name, "") for idx, mg in enumerate(context.scene.i3dio_merge_groups)], key=lambda x: x[1]
        )
        return merge_groups_item_list

    enum: EnumProperty(items=get_enum_options, name="Items")

    def execute(self, context):
        obj = context.object
        selected_mg_index = int(self.enum)
        if obj.i3d_merge_group_index != selected_mg_index:
            old_mg_index = obj.i3d_merge_group_index
            obj.i3d_merge_group_index = selected_mg_index
            if old_mg_index != -1:
                remove_merge_group_if_empty(context, old_mg_index)
            context.area.tag_redraw()
        else:
            print("same mg")
        return {"FINISHED"}

    def invoke(self, context, event):
        context.window_manager.invoke_search_popup(self)
        return {"RUNNING_MODAL"}


@register
class I3D_IO_OT_new_merge_group(bpy.types.Operator):
    bl_idname = "i3dio.new_merge_group"
    bl_label = "New Merge Group"
    bl_description = "Create a new merge group"
    bl_options = {'INTERNAL', 'UNDO'}

    def execute(self, context):
        merge_group_default_name = "MergeGroup"

        obj = context.object
        name = merge_group_default_name
        count = 1
        while context.scene.i3dio_merge_groups.find(name) != -1:
            name = f"{merge_group_default_name}.{count:03d}"
            count += 1
        mg = context.scene.i3dio_merge_groups.add()

        mg.name = name
        mg.root = obj
        old_mg_index = obj.i3d_merge_group_index
        obj.i3d_merge_group_index = len(context.scene.i3dio_merge_groups) - 1
        if old_mg_index != -1:
            remove_merge_group_if_empty(context, old_mg_index)
        return {'FINISHED'}


def remove_merge_group_if_empty(context, mg_index):
    mg_member_count = 0
    objects_in_higher_indexed_merge_groups = []
    for obj in context.scene.objects:
        if obj.type == 'MESH' and obj.i3d_merge_group_index != -1:
            if obj.i3d_merge_group_index == mg_index:
                mg_member_count += 1
            else:
                objects_in_higher_indexed_merge_groups.append(obj)
    if mg_member_count == 0:
        context.scene.i3dio_merge_groups.remove(mg_index)
        for obj in objects_in_higher_indexed_merge_groups[mg_index::]:
            obj.i3d_merge_group_index -= 1
    else:
        print(f"{mg_member_count} members left in '{context.scene.i3dio_merge_groups[mg_index]}'")


@register
class I3D_IO_OT_remove_from_merge_group(bpy.types.Operator):
    bl_idname = "i3dio.remove_from_merge_group"
    bl_label = "Remove From Merge Group"
    bl_description = "Remove this object from it's current merge group"
    bl_options = {'INTERNAL', 'UNDO'}

    def execute(self, context):
        old_mg_index = context.object.i3d_merge_group_index
        context.object.i3d_merge_group_index = -1
        remove_merge_group_if_empty(context, old_mg_index)
        return {'FINISHED'}


@register
class I3D_IO_OT_select_merge_group_root(bpy.types.Operator):
    bl_idname = "i3dio.select_merge_group_root"
    bl_label = "Select Merge Group Root"
    bl_description = "When greyed out it means that the current object is the merge group root"
    bl_options = {'INTERNAL', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return context.scene.i3dio_merge_groups[context.object.i3d_merge_group_index].root is not context.object

    def execute(self, context):
        context.scene.i3dio_merge_groups[context.object.i3d_merge_group_index].root = context.object
        return {'FINISHED'}


@register
class I3D_IO_OT_select_mg_objects(bpy.types.Operator):
    bl_idname = "i3dio.select_mg_objects"
    bl_label = "Select Objects in MG"
    bl_description = "Select all objects in the same merge group"
    bl_options = {'INTERNAL', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return context.object.i3d_merge_group_index != -1

    def execute(self, context):
        for obj in context.scene.objects:
            mg_index = context.object.i3d_merge_group_index
            if obj.i3d_merge_group_index == mg_index:
                obj.select_set(True)
        return {'FINISHED'}


@persistent
def handle_old_merge_groups(dummy):
    for scene in bpy.data.scenes:
        for obj in scene.objects:
            if (old_mg := obj.get('i3d_merge_group')) is not None:
                group_id = old_mg.get('group_id')
                is_root = old_mg.get('is_root')
                if group_id is not None and group_id != "":
                    if (mg_idx := scene.i3dio_merge_groups.find(group_id)) != -1:
                        mg = scene.i3dio_merge_groups[mg_idx]
                        obj.i3d_merge_group_index = mg_idx
                    else:
                        mg = scene.i3dio_merge_groups.add()
                        mg.name = group_id
                        obj.i3d_merge_group_index = len(scene.i3dio_merge_groups) - 1
                    if is_root is not None and is_root == 1:
                        mg.root = obj
                del obj['i3d_merge_group']


@register
class I3D_IO_PT_mapping_bone_attributes(Panel):
    bl_space_type = 'PROPERTIES'
    bl_region_type = 'WINDOW'
    bl_label = "I3D Mapping"
    bl_context = 'bone'

    @classmethod
    def poll(cls, context):
        return context.bone or context.edit_bone

    def draw(self, context):
        layout = self.layout
        layout.use_property_split = True
        layout.use_property_decorate = False
        bone = context.bone or context.edit_bone
        draw_i3d_mapping_box(layout, bone.i3d_mapping)


@register
class I3D_IO_PT_Object_Presets(presets.PresetPanel, Panel):
    bl_label = "Object Presets"
    preset_operator = "script.execute_preset"
    preset_add_operator = "i3dio.add_object_preset"

    @property
    def preset_subdir(self):
        subdir = presets.PresetSubdir() / 'object'
        match bpy.context.object.type:
            case 'EMPTY':
                return subdir / 'empty'
            case 'MESH':
                return subdir / 'mesh'
            case 'LIGHT':
                return subdir / 'light'
            case _:
                return subdir


# Presets save configured values, including temporarily inapplicable properties.
_OBJECT_PRESET_PROPERTIES = {
    'ALL': (
        'locked_group',
        'clip_distance',
        'min_clip_distance',
        'object_mask',
    ),
    'MESH': (
        'rigid_body_type',
        'collision',
        'collision_filter_group',
        'collision_filter_mask',
        'compound',
        'trigger',
        'restitution',
        'static_friction',
        'dynamic_friction',
        'linear_damping',
        'angular_damping',
        'density',
        'solver_iteration_count',
        'split_type',
        'split_uvs',
    ),
    'EMPTY': (
        'lod_distances',
        'lod_blending',
        'use_parent',
        'minute_of_day_start',
        'minute_of_day_end',
        'day_of_year_start',
        'day_of_year_end',
        'weather_required_mask',
        'weather_prevent_mask',
        'viewer_spaciality_required_mask',
        'viewer_spaciality_prevent_mask',
        'render_invisible',
        'visible_shader_parameter',
        'joint',
        'projection',
        'projection_distance',
        'projection_angle',
        'x_axis_drive',
        'y_axis_drive',
        'z_axis_drive',
        'drive_position',
        'drive_force_limit',
        'drive_spring',
        'drive_damping',
        'breakable_joint',
        'joint_break_force',
        'joint_break_torque',
    ),
}


@register
class I3D_IO_OT_Object_Add_Preset(AddPresetBase, Operator):
    bl_idname = "i3dio.add_object_preset"
    bl_label = "Add an Object Preset"
    preset_menu = "I3D_IO_PT_Object_Presets"

    @property
    def preset_values(self):
        names = _OBJECT_PRESET_PROPERTIES['ALL'] + _OBJECT_PRESET_PROPERTIES.get(bpy.context.object.type, ())
        base_values = [f"bpy.context.object.i3d_attributes.{name}" for name in names]
        match bpy.context.object.type:
            case 'MESH':
                base_values.extend(
                    [
                        f"bpy.context.object.data.i3d_attributes.{name}"
                        for name, _definition in I3DNodeShapeAttributes.i3d_schema.exported()
                    ]
                )
            case 'LIGHT':
                base_values.extend(
                    presets.schema_preset_values(
                        "bpy.context.object.data.i3d_attributes", light.I3DNodeLightAttributes.i3d_schema
                    )
                )
        return base_values

    preset_subdir = I3D_IO_PT_Object_Presets.preset_subdir


@persistent
def handle_old_lod_distances(dummy):
    for obj in bpy.data.objects:
        if obj.type == 'EMPTY' and 'lod_distance' in obj.get('i3d_attributes', {}):
            current_lod = obj['i3d_attributes']['lod_distance']
            try:
                # Convert old string to list of floats
                lod_distance_values = [float(x) for x in current_lod.split()]

                # Ensure the list has exactly 4 elements, padding with 0.0 for missing values
                value_count = min(len(lod_distance_values), 4)
                lod_distance_values = (lod_distance_values + [0.0] * 4)[:4]
                lod_distance_values[0] = 0.0

                # Each value (except the first) must be >= the previous one
                # Only apply constraints to the original (unpadded) values
                for i in range(1, value_count):
                    if lod_distance_values[i] < lod_distance_values[i - 1]:
                        lod_distance_values[i] = lod_distance_values[i - 1]

                obj.i3d_attributes.lod_distances = lod_distance_values
                del obj['i3d_attributes']['lod_distance']
            except (ValueError, AttributeError):
                pass


@persistent
def handle_old_reference_paths(dummy):
    for obj in bpy.data.objects:
        if obj.type == 'EMPTY' and (path := obj.get('i3d_reference_path')) is not None:
            obj.i3d_reference.path = path
            del obj['i3d_reference_path']


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.Object.i3d_merge_group_index = IntProperty(default=-1)
    bpy.types.Object.i3d_mapping = PointerProperty(type=I3DMappingData)
    bpy.types.Bone.i3d_mapping = PointerProperty(type=I3DMappingData)
    bpy.types.EditBone.i3d_mapping = PointerProperty(type=I3DMappingData)
    bpy.types.Object.i3d_reference = PointerProperty(type=I3DReferenceData)
    bpy.types.Scene.i3dio_merge_groups = CollectionProperty(type=I3DMergeGroup)
    bpy.types.Object.i3d_merge_children = PointerProperty(type=I3DMergeChildren)
    bpy.types.Object.i3d_motion_path_array = PointerProperty(type=I3DMotionPathArray)
    load_post.append(handle_old_merge_groups)
    load_post.append(handle_old_lod_distances)
    load_post.append(handle_old_reference_paths)


def unregister():
    load_post.remove(handle_old_reference_paths)
    load_post.remove(handle_old_lod_distances)
    load_post.remove(handle_old_merge_groups)
    del bpy.types.Object.i3d_motion_path_array
    del bpy.types.Object.i3d_merge_children
    del bpy.types.Scene.i3dio_merge_groups
    del bpy.types.Object.i3d_reference
    del bpy.types.EditBone.i3d_mapping
    del bpy.types.Bone.i3d_mapping
    del bpy.types.Object.i3d_mapping
    del bpy.types.Object.i3d_merge_group_index

    for cls in classes:
        bpy.utils.unregister_class(cls)
