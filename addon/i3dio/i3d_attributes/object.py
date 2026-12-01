import bpy
from bpy.props import (
    BoolProperty,
    EnumProperty,
    FloatProperty,
    FloatVectorProperty,
    IntProperty,
    PointerProperty,
    StringProperty,
)

from ..collision_data import COLLISION_PRESET_CUSTOM, COLLISIONS, get_collision_preset_enum_items
from ..constants import I3D_MAX

_UPDATING_COLLISION_PRESET = "_updating_collision_preset"


class I3DNodeObjectAttributes(bpy.types.PropertyGroup):
    i3d_map = {
        'locked_group': {'name': 'lockedgroup', 'default': False, 'preset_group': 'ALL'},
        'visibility': {
            'name': 'visibility',
            'default': True,
            'tracking': {'member_path': 'hide_render', 'mapping': {True: False, False: True}},
        },
        'clip_distance': {'name': 'clipDistance', 'default': 1000000.0, 'preset_group': 'ALL'},
        'min_clip_distance': {'name': 'minClipDistance', 'default': 0.0, 'preset_group': 'ALL'},
        'object_mask': {'name': 'objectMask', 'default': '0', 'type': 'HEX', 'preset_group': 'ALL'},
        'rigid_body_type': {'default': 'none', 'preset_group': 'MESH'},
        'lod_distances': {'name': 'lodDistance', 'default': (0.0, 0.0, 0.0, 0.0), 'preset_group': 'EMPTY'},
        'lod_blending': {'name': 'lodBlending', 'default': True, 'preset_group': 'EMPTY'},
        'collision': {'name': 'collision', 'default': True, 'preset_group': 'MESH'},
        'collision_filter_group': {
            'name': 'collisionFilterGroup',
            'default': 'ff',
            'type': 'HEX',
            'preset_group': 'MESH',
        },
        'collision_filter_mask': {
            'name': 'collisionFilterMask',
            'default': 'ff',
            'type': 'HEX',
            'preset_group': 'MESH',
        },
        'compound': {'name': 'compound', 'default': False, 'preset_group': 'MESH'},
        'trigger': {'name': 'trigger', 'default': False, 'preset_group': 'MESH'},
        'restitution': {'name': 'restitution', 'default': 0.0, 'preset_group': 'MESH'},
        'static_friction': {'name': 'staticFriction', 'default': 0.5, 'preset_group': 'MESH'},
        'dynamic_friction': {'name': 'dynamicFriction', 'default': 0.5, 'preset_group': 'MESH'},
        'linear_damping': {'name': 'linearDamping', 'default': 0.0, 'preset_group': 'MESH'},
        'angular_damping': {'name': 'angularDamping', 'default': 0.01, 'preset_group': 'MESH'},
        'density': {'name': 'density', 'default': 1.0, 'preset_group': 'MESH'},
        'solver_iteration_count': {'name': 'solverIterationCount', 'default': 4, 'preset_group': 'MESH'},
        'split_type': {'name': 'splitType', 'default': 0, 'preset_group': 'MESH'},
        'split_uvs': {'name': 'splitUvs', 'default': (0.0, 0.0, 1.0, 1.0, 1.0), 'preset_group': 'MESH'},
        'use_parent': {'name': 'useParent', 'default': True, 'preset_group': 'EMPTY'},
        'minute_of_day_start': {'name': 'minuteOfDayStart', 'default': 0, 'preset_group': 'EMPTY'},
        'minute_of_day_end': {'name': 'minuteOfDayEnd', 'default': 0, 'preset_group': 'EMPTY'},
        'day_of_year_start': {'name': 'dayOfYearStart', 'default': 0, 'preset_group': 'EMPTY'},
        'day_of_year_end': {'name': 'dayOfYearEnd', 'default': 0, 'preset_group': 'EMPTY'},
        'weather_required_mask': {
            'name': 'weatherRequiredMask',
            'default': '0',
            'type': 'HEX',
            'preset_group': 'EMPTY',
        },
        'weather_prevent_mask': {'name': 'weatherPreventMask', 'default': '0', 'type': 'HEX', 'preset_group': 'EMPTY'},
        'viewer_spaciality_required_mask': {
            'name': 'viewerSpacialityRequiredMask',
            'default': '0',
            'type': 'HEX',
            'preset_group': 'EMPTY',
        },
        'viewer_spaciality_prevent_mask': {
            'name': 'viewerSpacialityPreventMask',
            'default': '0',
            'type': 'HEX',
            'preset_group': 'EMPTY',
        },
        'render_invisible': {'name': 'renderInvisible', 'default': False, 'preset_group': 'EMPTY'},
        'visible_shader_parameter': {'name': 'visibleShaderParameter', 'default': 1.0, 'preset_group': 'EMPTY'},
        'joint': {'name': 'joint', 'default': False, 'preset_group': 'EMPTY'},
        'projection': {'name': 'projection', 'default': False, 'preset_group': 'EMPTY'},
        'projection_distance': {'name': 'projDistance', 'default': 0.01, 'preset_group': 'EMPTY'},
        'projection_angle': {'name': 'projAngle', 'default': 0.01, 'preset_group': 'EMPTY'},
        'x_axis_drive': {'name': 'xAxisDrive', 'default': False, 'preset_group': 'EMPTY'},
        'y_axis_drive': {'name': 'yAxisDrive', 'default': False, 'preset_group': 'EMPTY'},
        'z_axis_drive': {'name': 'zAxisDrive', 'default': False, 'preset_group': 'EMPTY'},
        'drive_position': {'name': 'drivePos', 'default': False, 'preset_group': 'EMPTY'},
        'drive_force_limit': {'name': 'driveForceLimit', 'default': 100000.0, 'preset_group': 'EMPTY'},
        'drive_spring': {'name': 'driveSpring', 'default': 1.0, 'preset_group': 'EMPTY'},
        'drive_damping': {'name': 'driveDamping', 'default': 0.01, 'preset_group': 'EMPTY'},
        'breakable_joint': {'name': 'breakableJoint', 'default': False, 'preset_group': 'EMPTY'},
        'joint_break_force': {'name': 'jointBreakForce', 'default': 0.0, 'preset_group': 'EMPTY'},
        'joint_break_torque': {'name': 'jointBreakTorque', 'default': 0.0, 'preset_group': 'EMPTY'},
    }

    locked_group: BoolProperty(
        name="Locked Group",
        description="Enable this option to treat the object as a 'locked group' in Giants Editor. "
        "When the hierarchy is collapsed and you select any of its child objects in the viewport, "
        "the parent object (the locked group) will be selected instead.",
        default=i3d_map['locked_group']['default'],
    )

    visibility: BoolProperty(name="Visibility", description="Visibility", default=i3d_map['visibility']['default'])

    visibility_tracking: BoolProperty(
        name="Render Visibility",
        description="Can be found at: Object Properties -> Visibility -> Renders "
        "(can also be toggled through outliner)",
        default=True,
    )

    lod_distances: FloatVectorProperty(
        name="LOD Distance",
        description="Defines the level-of-detail (LOD) distances for rendering. "
        "The first value is always 0, and each subsequent value must be equal to or greater than the previous one.",
        size=4,
        default=i3d_map['lod_distances']['default'],
        min=0.0,
    )

    lod_blending: BoolProperty(
        name="LOD Blending", description="Enable LOD blending", default=i3d_map['lod_blending']['default']
    )

    clip_distance: FloatProperty(
        name="Clip Distance",
        description="Anything above this distance to the camera, wont be rendered",
        default=i3d_map['clip_distance']['default'],
        min=0.0,
        max=I3D_MAX,
        soft_min=0,
        soft_max=65535.0,
    )

    min_clip_distance: FloatProperty(
        name="Min Clip Distance",
        description="Anything below this distance to the camera, wont be rendered",
        default=i3d_map['min_clip_distance']['default'],
        min=0.0,
        max=I3D_MAX,
        soft_min=0,
        soft_max=65535.0,
    )

    object_mask: StringProperty(
        name="Object Mask",
        description="Used for determining if the object interacts with certain rendering effects",
        default=i3d_map['object_mask']['default'],
    )

    rigid_body_type: EnumProperty(
        name="Rigid Body Type",
        description="Select rigid body type",
        items=[
            ('none', 'None', "No rigidbody for this object"),
            ('static', 'Static', "Inanimate object with infinite mass"),
            ('dynamic', 'Dynamic', "Object moves with physics"),
            ('kinematic', 'Kinematic', "Object moves without physics"),
            ('compoundChild', 'Compound Child', "Uses the collision of a higher-level object marked as 'compound'"),
        ],
        default=i3d_map['rigid_body_type']['default'],
    )

    collision: BoolProperty(
        name="Collision", description="Does the object take part in collisions", default=i3d_map['collision']['default']
    )

    def _set_collision_filter_values(self, group: str, mask: str) -> None:
        if self.collision_filter_group != group:
            self.collision_filter_group = group

        if self.collision_filter_mask != mask:
            self.collision_filter_mask = mask

    def _find_matching_collision_preset(self) -> str:
        group = self.collision_filter_group.lower().strip()
        mask = self.collision_filter_mask.lower().strip()

        for name, preset in COLLISIONS["presets"].items():
            if preset.group_hex.lower() == group and preset.mask_hex.lower() == mask:
                return name

        return COLLISION_PRESET_CUSTOM

    def update_collision_preset_name(self, context):
        """Update group/mask when selecting a collision preset."""
        preset_name = self.collision_preset_name
        if preset_name == COLLISION_PRESET_CUSTOM:
            return

        if (preset := COLLISIONS["presets"].get(preset_name)) is None:
            return
        self[_UPDATING_COLLISION_PRESET] = True
        try:
            self._set_collision_filter_values(preset.group_hex, preset.mask_hex)
        finally:
            if _UPDATING_COLLISION_PRESET in self:
                del self[_UPDATING_COLLISION_PRESET]

    def update_collision_filter_value(self, context):
        """Set enum to matching preset or Custom when values are edited manually."""
        if self.get(_UPDATING_COLLISION_PRESET, False):
            return

        if self.collision_preset_name != (matching_preset := self._find_matching_collision_preset()):
            self.collision_preset_name = matching_preset

    collision_preset_name: EnumProperty(
        name="Collision Preset Name",
        description="The name of the collision preset to use",
        items=get_collision_preset_enum_items,
        update=update_collision_preset_name,
    )

    collision_filter_group: StringProperty(
        name="Collision Filter Group",
        description="The objects collision filter group as a hexadecimal value",
        default=i3d_map['collision_filter_group']['default'],
        update=update_collision_filter_value,
    )

    collision_filter_mask: StringProperty(
        name="Collision Filter Mask",
        description="The objects collision filter mask as a hexadecimal value",
        default=i3d_map['collision_filter_mask']['default'],
        update=update_collision_filter_value,
    )

    compound: BoolProperty(name="Compound", description="Compound", default=i3d_map['compound']['default'])

    trigger: BoolProperty(name="Trigger", description="Trigger", default=i3d_map['trigger']['default'])

    restitution: FloatProperty(
        name="Restitution",
        description="Bounciness of the surface",
        default=i3d_map['restitution']['default'],
        min=0,
        max=1,
    )

    static_friction: FloatProperty(
        name="Static Friction",
        description="The force that resists motion between two non-moving surfaces",
        default=i3d_map['static_friction']['default'],
        min=0,
        max=1,
    )

    dynamic_friction: FloatProperty(
        name="Dynamic Friction",
        description="The force that resists motion between two moving surfaces",
        default=i3d_map['dynamic_friction']['default'],
        min=0,
        max=1,
    )

    linear_damping: FloatProperty(
        name="Linear Damping",
        description="Defines the slowdown factor for linear movement, affecting speed",
        default=i3d_map['linear_damping']['default'],
        min=0,
        max=1,
    )

    angular_damping: FloatProperty(
        name="Angular Damping",
        description="Defines the slowdown factor for angular movement, affecting spin",
        default=i3d_map['angular_damping']['default'],
        min=0,
        max=1,
    )

    density: FloatProperty(
        name="Density",
        description="Used with the shape of the object to calculate mass. "
        "The higher the number, the heavier the object",
        default=i3d_map['density']['default'],
        min=0,
        max=20,
    )

    solver_iteration_count: IntProperty(
        name="Solver Iteration Count",
        description="The number of iterations the physics engine uses to solve the constraints",
        default=i3d_map['solver_iteration_count']['default'],
        min=1,
        max=20,
    )

    split_type: IntProperty(
        name="Split Type",
        description="Split type determines what type of tree it is. For custom tree type use a number over 19",
        default=i3d_map['split_type']['default'],
        min=0,
        max=200,
    )

    split_uvs: FloatVectorProperty(
        name="Split UVs",
        description="Min U, Min V, Max U, Max V, UV World Scale",
        size=5,
        default=i3d_map['split_uvs']['default'],
        min=0,
        max=I3D_MAX,
    )

    use_parent: BoolProperty(
        name="Use Parent", description="Inherits visibility condition attributes from the parent object", default=True
    )

    minute_of_day_start: IntProperty(
        name="Minute of Day Start",
        description="The minute of the day when visibility is enabled.\nExample: 8:00 AM = 480, 8:00 PM = 1200",
        default=i3d_map['minute_of_day_start']['default'],
        max=1440,
        min=0,
    )

    minute_of_day_end: IntProperty(
        name="Minute of Day End",
        description="The minute of the day when visibility is disabled.\nExample: 8:00 AM = 480, 8:00 PM = 1200",
        default=i3d_map['minute_of_day_end']['default'],
        max=1440,
        min=0,
    )

    day_of_year_start: IntProperty(
        name="Day of Year Start",
        description="The day of the year when visibility is enabled",
        default=i3d_map['day_of_year_start']['default'],
        max=365,
        min=0,
    )

    day_of_year_end: IntProperty(
        name="Day of Year End",
        description="The day of the year when visibility is disabled",
        default=i3d_map['day_of_year_end']['default'],
        max=365,
        min=0,
    )

    weather_required_mask: StringProperty(
        name="Weather Required Mask (Hex)",
        description="Defines the required weather conditions as a hexadecimal value.\n"
        "Examples: Winter = 400, Winter + Snow = 408",
        default=i3d_map['weather_required_mask']['default'],
    )

    weather_prevent_mask: StringProperty(
        name="Weather Prevent Mask (Hex)",
        description="Defines the weather conditions that prevent visibility as a hexadecimal value.\n"
        "Examples: Summer = 100, Summer + Sun = 101",
        default=i3d_map['weather_prevent_mask']['default'],
    )

    viewer_spaciality_required_mask: StringProperty(
        name="Viewer Spaciality Required Mask (Hex)",
        description="Defines the required viewer spaciality conditions as a hexadecimal value",
        default=i3d_map['viewer_spaciality_required_mask']['default'],
    )

    viewer_spaciality_prevent_mask: StringProperty(
        name="Viewer Spaciality Prevent Mask (Hex)",
        description="Defines the viewer spaciality conditions that prevent visibility as a hexadecimal value",
        default=i3d_map['viewer_spaciality_prevent_mask']['default'],
    )

    render_invisible: BoolProperty(
        name="Render Invisible",
        description="If enabled, the object is always rendered.\n"
        "Visibility must be controlled in the shader using the visible shader parameter",
        default=i3d_map['render_invisible']['default'],
    )

    visible_shader_parameter: FloatProperty(
        name="Visible Shader Parameter",
        description="Specifies the value applied to the visibility shader parameter when the object is visible.\n"
        "If conditions are not met, 0 is passed to the shader",
        default=i3d_map['visible_shader_parameter']['default'],
        min=-100,
        max=100,
    )

    joint: BoolProperty(name="Joint", description="Enable use of joint", default=i3d_map['joint']['default'])
    projection: BoolProperty(
        name="Enable joint projection", description="Enables use of joint", default=i3d_map['projection']['default']
    )
    x_axis_drive: BoolProperty(
        name="X Axis Drive", description="Enable x axis drive", default=i3d_map['x_axis_drive']['default']
    )
    y_axis_drive: BoolProperty(
        name="Y Axis Drive", description="Enable y axis drive", default=i3d_map['y_axis_drive']['default']
    )
    z_axis_drive: BoolProperty(
        name="Z Axis Drive", description="Enable z axis drive", default=i3d_map['z_axis_drive']['default']
    )
    drive_position: BoolProperty(
        name="Drive Position", description="Enable drive position", default=i3d_map['drive_position']['default']
    )
    projection_distance: FloatProperty(
        name="Projection Distance",
        description="Projection distance",
        default=i3d_map['projection_distance']['default'],
        min=0,
        max=I3D_MAX,
    )
    projection_angle: FloatProperty(
        name="Projection Angle",
        description="Projection angle",
        default=i3d_map['projection_angle']['default'],
        min=0,
        max=I3D_MAX,
    )
    drive_force_limit: FloatProperty(
        name="Drive Force Limit",
        description="Drive Force Limit",
        default=i3d_map['drive_force_limit']['default'],
        min=0,
        max=I3D_MAX,
    )
    drive_spring: FloatProperty(
        name="Drive Spring", description="Drive Spring", default=i3d_map['drive_spring']['default'], min=0, max=I3D_MAX
    )
    drive_damping: FloatProperty(
        name="Drive Damping",
        description="Drive Damping",
        default=i3d_map['drive_damping']['default'],
        min=0,
        max=I3D_MAX,
    )
    breakable_joint: BoolProperty(
        name="Breakable", description="Breakable joint", default=i3d_map['breakable_joint']['default']
    )
    joint_break_force: FloatProperty(
        name="Break Force",
        description="Joint break force",
        default=i3d_map['joint_break_force']['default'],
        min=0,
        max=I3D_MAX,
    )
    joint_break_torque: FloatProperty(
        name="Break Torque",
        description="Joint break torque",
        default=i3d_map['joint_break_torque']['default'],
        min=0,
        max=I3D_MAX,
    )

    exclude_from_export: BoolProperty(
        name="Exclude from Export",
        description="If checked, this object and its children will be excluded from export",
        default=False,
    )

    collapse_armature: BoolProperty(
        name="Collapse Armature",
        description=(
            "If enabled, the armature itself will not be exported. "
            "Instead, its root bones will take its position in the scene graph. "
            "If disabled, the armature will be exported as a transform group, "
            "with bones structured as they appear in Blender."
        ),
        default=True,
    )


_CLASSES = (I3DNodeObjectAttributes,)
_register, _unregister = bpy.utils.register_classes_factory(_CLASSES)


def register() -> None:
    _register()
    bpy.types.Object.i3d_attributes = PointerProperty(type=I3DNodeObjectAttributes)


def unregister() -> None:
    del bpy.types.Object.i3d_attributes
    _unregister()
