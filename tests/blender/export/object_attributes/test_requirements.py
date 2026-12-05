"""Visibility condition and joint requirements across raw I3D exports."""

import pytest


def test_visibility_conditions_return_after_turning_off_parent_inheritance(make_object, export_node):
    obj = make_object("VisibilityConditions")
    attrs = obj.i3d_attributes
    attrs.use_parent = False
    attrs.minute_of_day_start = 480
    attrs.minute_of_day_end = 1200
    attrs.day_of_year_start = 60
    attrs.day_of_year_end = 300
    attrs.weather_required_mask = "0x408"
    attrs.weather_prevent_mask = "101"
    attrs.viewer_spaciality_required_mask = "a0"
    attrs.viewer_spaciality_prevent_mask = "20"
    attrs.render_invisible = True
    attrs.visible_shader_parameter = 0.625
    expected = {
        "useParent": "false",
        "minuteOfDayStart": "480",
        "minuteOfDayEnd": "1200",
        "dayOfYearStart": "60",
        "dayOfYearEnd": "300",
        "weatherRequiredMask": "1032",
        "weatherPreventMask": "257",
        "viewerSpacialityRequiredMask": "160",
        "viewerSpacialityPreventMask": "32",
        "renderInvisible": "true",
    }
    before = export_node(obj)

    attrs.use_parent = True
    assert (expected.keys() | {"visibleShaderParameter"}).isdisjoint(export_node(obj).attrib)

    attrs.use_parent = False
    after = export_node(obj)
    for node in (before, after):
        assert {key: node.get(key) for key in expected} == expected
        assert float(node.attrib["visibleShaderParameter"]) == pytest.approx(0.625)


def test_joint_settings_return_after_reenabling_joint(make_object, export_node):
    obj = make_object("Joint")
    attrs = obj.i3d_attributes
    attrs.joint = True
    defaults = export_node(obj)

    attrs.projection = True
    attrs.x_axis_drive = True
    attrs.y_axis_drive = True
    attrs.z_axis_drive = True
    attrs.drive_position = True
    attrs.breakable_joint = True
    attrs.projection_distance = 0.25
    attrs.projection_angle = 0.5
    attrs.drive_force_limit = 5000
    attrs.drive_spring = 2.5
    attrs.drive_damping = 0.125
    attrs.joint_break_force = 40
    attrs.joint_break_torque = 80
    enabled_flags = {"joint", "projection", "xAxisDrive", "yAxisDrive", "zAxisDrive", "drivePos", "breakableJoint"}
    floats = {
        "projDistance": 0.25,
        "projAngle": 0.5,
        "driveForceLimit": 5000,
        "driveSpring": 2.5,
        "driveDamping": 0.125,
        "jointBreakForce": 40,
        "jointBreakTorque": 80,
    }
    assert ((enabled_flags - {"joint"}) | floats.keys()).isdisjoint(defaults.attrib)
    before = export_node(obj)

    attrs.joint = False
    assert (enabled_flags | floats.keys()).isdisjoint(export_node(obj).attrib)

    attrs.joint = True
    after = export_node(obj)
    for node in (before, after):
        assert {key: node.get(key) for key in enabled_flags} == dict.fromkeys(enabled_flags, "true")
        assert {key: float(node.attrib[key]) for key in floats} == pytest.approx(floats)
