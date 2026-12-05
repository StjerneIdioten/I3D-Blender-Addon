from functools import partial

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
from .schema import I3DSchema, TrackingDefinition, exported, parse_hex_u32, stored

_UPDATING_COLLISION_PRESET = "_updating_collision_preset"
# Preserve the legacy export warning for object masks outside the unsigned 32-bit range.
_parse_object_mask = partial(parse_hex_u32, warn_on_range_error=True)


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


class ObjectProperties:
    locked_group = exported(
        BoolProperty(
            name="Locked Group",
            description="Enable this option to treat the object as a 'locked group' in Giants Editor. "
            "When the hierarchy is collapsed and you select any of its child objects in the viewport, "
            "the parent object (the locked group) will be selected instead.",
            default=False,
        ),
        i3d_name='lockedgroup',
        i3d_default=False,
    )
    visibility = exported(
        BoolProperty(name="Visibility", description="Visibility", default=True),
        i3d_name='visibility',
        i3d_default=True,
        tracking=TrackingDefinition(
            member_path='hide_render',
            toggle=BoolProperty(
                name="Render Visibility",
                description="Can be found at: Object Properties -> Visibility -> Renders "
                "(can also be toggled through outliner)",
                default=True,
            ),
            mapping={True: False, False: True},
        ),
    )
    lod_distances = exported(
        FloatVectorProperty(
            name="LOD Distance",
            description="Defines the level-of-detail (LOD) distances for rendering. "
            "The first value is always 0, and each subsequent value must be equal to or greater than the previous one.",
            size=4,
            default=(0.0, 0.0, 0.0, 0.0),
            min=0.0,
        ),
        i3d_name='lodDistance',
        i3d_default=(0.0, 0.0, 0.0, 0.0),
    )
    lod_blending = exported(
        BoolProperty(name="LOD Blending", description="Enable LOD blending", default=True),
        i3d_name='lodBlending',
        i3d_default=True,
    )
    clip_distance = exported(
        FloatProperty(
            name="Clip Distance",
            description="Anything above this distance to the camera, wont be rendered",
            default=1000000.0,
            min=0.0,
            max=I3D_MAX,
            soft_min=0,
            soft_max=65535.0,
        ),
        i3d_name='clipDistance',
        i3d_default=1000000.0,
    )
    min_clip_distance = exported(
        FloatProperty(
            name="Min Clip Distance",
            description="Anything below this distance to the camera, wont be rendered",
            default=0.0,
            min=0.0,
            max=I3D_MAX,
            soft_min=0,
            soft_max=65535.0,
        ),
        i3d_name='minClipDistance',
        i3d_default=0.0,
    )
    object_mask = exported(
        StringProperty(
            name="Object Mask",
            description="Used for determining if the object interacts with certain rendering effects",
            default='0',
        ),
        i3d_name='objectMask',
        i3d_default='0',
        converter=_parse_object_mask,
    )
    rigid_body_type = exported(
        EnumProperty(
            name="Rigid Body Type",
            description="Select rigid body type",
            items=[
                ('none', 'None', "No rigidbody for this object"),
                ('static', 'Static', "Inanimate object with infinite mass"),
                ('dynamic', 'Dynamic', "Object moves with physics"),
                ('kinematic', 'Kinematic', "Object moves without physics"),
                ('compoundChild', 'Compound Child', "Uses the collision of a higher-level object marked as 'compound'"),
            ],
            default='none',
        ),
        i3d_name=lambda value: value,
        i3d_default='none',
        converter=lambda _value: 1,
    )
    collision = exported(
        BoolProperty(name="Collision", description="Does the object take part in collisions", default=True),
        i3d_name='collision',
        i3d_default=True,
        requires=(rigid_body_type.not_equals('none'),),
    )
    collision_preset_name = stored(
        EnumProperty(
            name="Collision Preset Name",
            description="The name of the collision preset to use",
            items=get_collision_preset_enum_items,
            update=update_collision_preset_name,
        ),
        requires=(rigid_body_type.not_equals('none'),),
    )
    collision_filter_group = exported(
        StringProperty(
            name="Collision Filter Group",
            description="The objects collision filter group as a hexadecimal value",
            default='ff',
            update=update_collision_filter_value,
        ),
        i3d_name='collisionFilterGroup',
        i3d_default='ff',
        converter=_parse_object_mask,
        requires=(rigid_body_type.not_equals('none'),),
    )
    collision_filter_mask = exported(
        StringProperty(
            name="Collision Filter Mask",
            description="The objects collision filter mask as a hexadecimal value",
            default='ff',
            update=update_collision_filter_value,
        ),
        i3d_name='collisionFilterMask',
        i3d_default='ff',
        converter=_parse_object_mask,
        requires=(rigid_body_type.not_equals('none'),),
    )
    compound = exported(
        BoolProperty(name="Compound", description="Compound", default=False),
        i3d_name='compound',
        i3d_default=False,
        requires=(rigid_body_type.one_of('dynamic', 'kinematic'),),
    )
    trigger = exported(
        BoolProperty(name="Trigger", description="Trigger", default=False),
        i3d_name='trigger',
        i3d_default=False,
        requires=(rigid_body_type.not_equals('none'),),
    )
    restitution = exported(
        FloatProperty(
            name="Restitution",
            description="Bounciness of the surface",
            default=0.0,
            min=0,
            max=1,
        ),
        i3d_name='restitution',
        i3d_default=0.0,
        requires=(rigid_body_type.not_equals('none'),),
    )
    static_friction = exported(
        FloatProperty(
            name="Static Friction",
            description="The force that resists motion between two non-moving surfaces",
            default=0.5,
            min=0,
            max=1,
        ),
        i3d_name='staticFriction',
        i3d_default=0.5,
        requires=(rigid_body_type.not_equals('none'),),
    )
    dynamic_friction = exported(
        FloatProperty(
            name="Dynamic Friction",
            description="The force that resists motion between two moving surfaces",
            default=0.5,
            min=0,
            max=1,
        ),
        i3d_name='dynamicFriction',
        i3d_default=0.5,
        requires=(rigid_body_type.not_equals('none'),),
    )
    linear_damping = exported(
        FloatProperty(
            name="Linear Damping",
            description="Defines the slowdown factor for linear movement, affecting speed",
            default=0.0,
            min=0,
            max=1,
        ),
        i3d_name='linearDamping',
        i3d_default=0.0,
        requires=(rigid_body_type.not_equals('none'),),
    )
    angular_damping = exported(
        FloatProperty(
            name="Angular Damping",
            description="Defines the slowdown factor for angular movement, affecting spin",
            default=0.01,
            min=0,
            max=1,
        ),
        i3d_name='angularDamping',
        i3d_default=0.01,
        requires=(rigid_body_type.not_equals('none'),),
    )
    density = exported(
        FloatProperty(
            name="Density",
            description="Used with the shape of the object to calculate mass. "
            "The higher the number, the heavier the object",
            default=1.0,
            min=0,
            max=20,
        ),
        i3d_name='density',
        i3d_default=1.0,
        requires=(rigid_body_type.not_equals('none'),),
    )
    solver_iteration_count = exported(
        IntProperty(
            name="Solver Iteration Count",
            description="The number of iterations the physics engine uses to solve the constraints",
            default=4,
            min=1,
            max=20,
        ),
        i3d_name='solverIterationCount',
        i3d_default=4,
        requires=(rigid_body_type.not_equals('none'),),
    )
    split_type = exported(
        IntProperty(
            name="Split Type",
            description="Split type determines what type of tree it is. For custom tree type use a number over 19",
            default=0,
            min=0,
            max=200,
        ),
        i3d_name='splitType',
        i3d_default=0,
        requires=(rigid_body_type.equals('static'),),
    )
    split_uvs = exported(
        FloatVectorProperty(
            name="Split UVs",
            description="Min U, Min V, Max U, Max V, UV World Scale",
            size=5,
            default=(0.0, 0.0, 1.0, 1.0, 1.0),
            min=0,
            max=I3D_MAX,
        ),
        i3d_name='splitUvs',
        i3d_default=(0.0, 0.0, 1.0, 1.0, 1.0),
        requires=(split_type.not_equals(0),),
    )
    use_parent = exported(
        BoolProperty(
            name="Use Parent",
            description="Inherits visibility condition attributes from the parent object",
            default=True,
        ),
        i3d_name='useParent',
        i3d_default=True,
    )
    minute_of_day_start = exported(
        IntProperty(
            name="Minute of Day Start",
            description="The minute of the day when visibility is enabled.\nExample: 8:00 AM = 480, 8:00 PM = 1200",
            default=0,
            max=1440,
            min=0,
        ),
        i3d_name='minuteOfDayStart',
        i3d_default=0,
        requires=(use_parent.equals(False),),
    )
    minute_of_day_end = exported(
        IntProperty(
            name="Minute of Day End",
            description="The minute of the day when visibility is disabled.\nExample: 8:00 AM = 480, 8:00 PM = 1200",
            default=0,
            max=1440,
            min=0,
        ),
        i3d_name='minuteOfDayEnd',
        i3d_default=0,
        requires=(use_parent.equals(False),),
    )
    day_of_year_start = exported(
        IntProperty(
            name="Day of Year Start",
            description="The day of the year when visibility is enabled",
            default=0,
            max=365,
            min=0,
        ),
        i3d_name='dayOfYearStart',
        i3d_default=0,
        requires=(use_parent.equals(False),),
    )
    day_of_year_end = exported(
        IntProperty(
            name="Day of Year End",
            description="The day of the year when visibility is disabled",
            default=0,
            max=365,
            min=0,
        ),
        i3d_name='dayOfYearEnd',
        i3d_default=0,
        requires=(use_parent.equals(False),),
    )
    weather_required_mask = exported(
        StringProperty(
            name="Weather Required Mask (Hex)",
            description="Defines the required weather conditions as a hexadecimal value.\n"
            "Examples: Winter = 400, Winter + Snow = 408",
            default='0',
        ),
        i3d_name='weatherRequiredMask',
        i3d_default='0',
        converter=_parse_object_mask,
        requires=(use_parent.equals(False),),
    )
    weather_prevent_mask = exported(
        StringProperty(
            name="Weather Prevent Mask (Hex)",
            description="Defines the weather conditions that prevent visibility as a hexadecimal value.\n"
            "Examples: Summer = 100, Summer + Sun = 101",
            default='0',
        ),
        i3d_name='weatherPreventMask',
        i3d_default='0',
        converter=_parse_object_mask,
        requires=(use_parent.equals(False),),
    )
    viewer_spaciality_required_mask = exported(
        StringProperty(
            name="Viewer Spaciality Required Mask (Hex)",
            description="Defines the required viewer spaciality conditions as a hexadecimal value",
            default='0',
        ),
        i3d_name='viewerSpacialityRequiredMask',
        i3d_default='0',
        converter=_parse_object_mask,
        requires=(use_parent.equals(False),),
    )
    viewer_spaciality_prevent_mask = exported(
        StringProperty(
            name="Viewer Spaciality Prevent Mask (Hex)",
            description="Defines the viewer spaciality conditions that prevent visibility as a hexadecimal value",
            default='0',
        ),
        i3d_name='viewerSpacialityPreventMask',
        i3d_default='0',
        converter=_parse_object_mask,
        requires=(use_parent.equals(False),),
    )
    render_invisible = exported(
        BoolProperty(
            name="Render Invisible",
            description="If enabled, the object is always rendered.\n"
            "Visibility must be controlled in the shader using the visible shader parameter",
            default=False,
        ),
        i3d_name='renderInvisible',
        i3d_default=False,
        requires=(use_parent.equals(False),),
    )
    visible_shader_parameter = exported(
        FloatProperty(
            name="Visible Shader Parameter",
            description="Specifies the value applied to the visibility shader parameter when the object is visible.\n"
            "If conditions are not met, 0 is passed to the shader",
            default=1.0,
            min=-100,
            max=100,
        ),
        i3d_name='visibleShaderParameter',
        i3d_default=1.0,
        requires=(use_parent.equals(False),),
    )
    joint = exported(
        BoolProperty(name="Joint", description="Enable use of joint", default=False),
        i3d_name='joint',
        i3d_default=False,
    )
    projection = exported(
        BoolProperty(name="Enable joint projection", description="Enables use of joint", default=False),
        i3d_name='projection',
        i3d_default=False,
        requires=(joint.equals(True),),
    )
    x_axis_drive = exported(
        BoolProperty(name="X Axis Drive", description="Enable x axis drive", default=False),
        i3d_name='xAxisDrive',
        i3d_default=False,
        requires=(joint.equals(True),),
    )
    y_axis_drive = exported(
        BoolProperty(name="Y Axis Drive", description="Enable y axis drive", default=False),
        i3d_name='yAxisDrive',
        i3d_default=False,
        requires=(joint.equals(True),),
    )
    z_axis_drive = exported(
        BoolProperty(name="Z Axis Drive", description="Enable z axis drive", default=False),
        i3d_name='zAxisDrive',
        i3d_default=False,
        requires=(joint.equals(True),),
    )
    drive_position = exported(
        BoolProperty(name="Drive Position", description="Enable drive position", default=False),
        i3d_name='drivePos',
        i3d_default=False,
        requires=(joint.equals(True),),
    )
    projection_distance = exported(
        FloatProperty(
            name="Projection Distance",
            description="Projection distance",
            default=0.01,
            min=0,
            max=I3D_MAX,
        ),
        i3d_name='projDistance',
        i3d_default=0.01,
        requires=(joint.equals(True),),
    )
    projection_angle = exported(
        FloatProperty(
            name="Projection Angle",
            description="Projection angle",
            default=0.01,
            min=0,
            max=I3D_MAX,
        ),
        i3d_name='projAngle',
        i3d_default=0.01,
        requires=(joint.equals(True),),
    )
    drive_force_limit = exported(
        FloatProperty(
            name="Drive Force Limit",
            description="Drive Force Limit",
            default=100000.0,
            min=0,
            max=I3D_MAX,
        ),
        i3d_name='driveForceLimit',
        i3d_default=100000.0,
        requires=(joint.equals(True),),
    )
    drive_spring = exported(
        FloatProperty(name="Drive Spring", description="Drive Spring", default=1.0, min=0, max=I3D_MAX),
        i3d_name='driveSpring',
        i3d_default=1.0,
        requires=(joint.equals(True),),
    )
    drive_damping = exported(
        FloatProperty(
            name="Drive Damping",
            description="Drive Damping",
            default=0.01,
            min=0,
            max=I3D_MAX,
        ),
        i3d_name='driveDamping',
        i3d_default=0.01,
        requires=(joint.equals(True),),
    )
    breakable_joint = exported(
        BoolProperty(name="Breakable", description="Breakable joint", default=False),
        i3d_name='breakableJoint',
        i3d_default=False,
        requires=(joint.equals(True),),
    )
    joint_break_force = exported(
        FloatProperty(
            name="Break Force",
            description="Joint break force",
            default=0.0,
            min=0,
            max=I3D_MAX,
        ),
        i3d_name='jointBreakForce',
        i3d_default=0.0,
        requires=(joint.equals(True),),
    )
    joint_break_torque = exported(
        FloatProperty(
            name="Break Torque",
            description="Joint break torque",
            default=0.0,
            min=0,
            max=I3D_MAX,
        ),
        i3d_name='jointBreakTorque',
        i3d_default=0.0,
        requires=(joint.equals(True),),
    )
    exclude_from_export = stored(
        BoolProperty(
            name="Exclude from Export",
            description="If checked, this object and its children will be excluded from export",
            default=False,
        ),
    )
    collapse_armature = stored(
        BoolProperty(
            name="Collapse Armature",
            description=(
                "If enabled, the armature itself will not be exported. "
                "Instead, its root bones will take its position in the scene graph. "
                "If disabled, the armature will be exported as a transform group, "
                "with bones structured as they appear in Blender."
            ),
            default=True,
        ),
    )


@I3DSchema.from_definitions(ObjectProperties).install
class I3DNodeObjectAttributes(bpy.types.PropertyGroup):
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


_CLASSES = (I3DNodeObjectAttributes,)
_register, _unregister = bpy.utils.register_classes_factory(_CLASSES)


def register() -> None:
    _register()
    bpy.types.Object.i3d_attributes = PointerProperty(type=I3DNodeObjectAttributes)


def unregister() -> None:
    del bpy.types.Object.i3d_attributes
    _unregister()
