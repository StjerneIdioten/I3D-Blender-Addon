"""Rigid body requirements and collision filters in raw I3D shapes."""

import logging
import xml.etree.ElementTree as ET
from contextlib import nullcontext

import bpy
import pytest


@pytest.mark.parametrize(
    ("body_type", "compound"),
    [("static", None), ("dynamic", "true"), ("kinematic", "true"), ("compoundChild", None)],
    ids=["static", "dynamic", "kinematic", "compound-child"],
)
def test_rigid_body_type_controls_xml_flag_and_compound(body_type, compound, make_object, export_node):
    obj = make_object("Body", "MESH")
    attrs = obj.i3d_attributes
    attrs.rigid_body_type = body_type
    attrs.compound = True

    body = export_node(obj)
    flags = {"none", "static", "dynamic", "kinematic", "compoundChild"}
    assert flags.intersection(body.attrib) == {body_type}
    assert body.get(body_type) == "1"
    assert body.get("compound") == compound
    assert {"collision", "collisionFilterGroup", "collisionFilterMask", "angularDamping", "density"}.isdisjoint(
        body.attrib
    )


def test_physics_attributes_return_after_switching_from_none(make_object, export_node):
    obj = make_object("Body", "MESH")
    attrs = obj.i3d_attributes
    attrs.rigid_body_type = "dynamic"
    attrs.collision = False
    attrs.collision_filter_group = "0x2A"
    attrs.collision_filter_mask = "FFFFFFFF"
    attrs.compound = True
    attrs.trigger = True
    attrs.solver_iteration_count = 9
    attrs.restitution = 0.25
    attrs.static_friction = 0.75
    attrs.dynamic_friction = 0.125
    attrs.linear_damping = 0.5
    attrs.angular_damping = 0.125
    attrs.density = 2.5
    expected = {
        "dynamic": "1",
        "collision": "false",
        "collisionFilterGroup": "42",
        "collisionFilterMask": "4294967295",
        "compound": "true",
        "trigger": "true",
        "solverIterationCount": "9",
    }
    floats = {
        "restitution": 0.25,
        "staticFriction": 0.75,
        "dynamicFriction": 0.125,
        "linearDamping": 0.5,
        "angularDamping": 0.125,
        "density": 2.5,
    }
    before = export_node(obj)

    attrs.rigid_body_type = "none"
    disabled = export_node(obj)
    assert (expected.keys() | floats.keys() | {"none"}).isdisjoint(disabled.attrib)

    attrs.rigid_body_type = "dynamic"
    after = export_node(obj)
    for node in (before, after):
        assert {key: node.get(key) for key in expected} == expected
        assert {key: float(node.attrib[key]) for key in floats} == pytest.approx(floats)


def test_split_uvs_return_when_static_body_and_nonzero_type_are_restored(make_object, export_node):
    obj = make_object("Tree", "MESH")
    attrs = obj.i3d_attributes
    attrs.rigid_body_type = "static"
    attrs.split_type = 21
    attrs.split_uvs = (0.125, 0.25, 0.75, 0.875, 2.5)
    before = export_node(obj)

    attrs.rigid_body_type = "kinematic"
    assert {"splitType", "splitUvs"}.isdisjoint(export_node(obj).attrib)

    attrs.rigid_body_type = "static"
    static_again = export_node(obj)

    attrs.split_type = 0
    assert {"splitType", "splitUvs"}.isdisjoint(export_node(obj).attrib)

    attrs.split_type = 21
    nonzero_again = export_node(obj)
    for node in (before, static_again, nonzero_again):
        assert node.get("splitType") == "21"
        assert [float(value) for value in node.attrib["splitUvs"].split()] == pytest.approx(
            (0.125, 0.25, 0.75, 0.875, 2.5)
        )


def test_collision_preset_synchronizes_with_manual_filter_edits(collision_game_data, make_object, export_node):
    obj = make_object("Body", "MESH")
    attrs = obj.i3d_attributes
    attrs.rigid_body_type = "dynamic"
    attrs.collision_preset_name = "VEHICLE"
    preset = export_node(obj)
    assert (preset.get("collisionFilterGroup"), preset.get("collisionFilterMask")) == ("8", "165")
    assert "collisionPresetName" not in preset.attrib

    attrs.collision_filter_group = "0"
    assert attrs.collision_preset_name == "CUSTOM"
    custom_group = export_node(obj)
    assert (custom_group.get("collisionFilterGroup"), custom_group.get("collisionFilterMask")) == ("0", "165")

    attrs.collision_filter_group = "8"
    assert attrs.collision_preset_name == "VEHICLE"
    attrs.collision_filter_mask = "3c"
    assert attrs.collision_preset_name == "CUSTOM"
    custom_mask = export_node(obj)
    assert (custom_mask.get("collisionFilterGroup"), custom_mask.get("collisionFilterMask")) == ("8", "60")

    attrs.collision_filter_mask = " A5 "
    assert attrs.collision_preset_name == "VEHICLE"
    matched = export_node(obj)
    assert (matched.get("collisionFilterGroup"), matched.get("collisionFilterMask")) == ("8", "165")


@pytest.mark.parametrize(
    ("value", "diagnostic", "level"),
    [
        ("not-hex", "not a valid hexadecimal value", logging.ERROR),
        ("-1", "outside the unsigned 32-bit range", logging.WARNING),
        ("100000000", "outside the unsigned 32-bit range", logging.WARNING),
    ],
    ids=["malformed", "negative", "overflow"],
)
@pytest.mark.parametrize(
    ("prop", "field", "other_prop", "other_field"),
    [
        ("collision_filter_group", "collisionFilterGroup", "collision_filter_mask", "collisionFilterMask"),
        ("collision_filter_mask", "collisionFilterMask", "collision_filter_group", "collisionFilterGroup"),
        ("object_mask", "objectMask", "collision_filter_mask", "collisionFilterMask"),
    ],
    ids=["collision-group", "collision-mask", "object-mask"],
)
def test_invalid_object_hex_value_is_reported_and_omitted(
    prop, field, other_prop, other_field, value, diagnostic, level, make_object, game_data, addon_log, tmp_path
):
    obj = make_object("Body", "MESH")
    attrs = obj.i3d_attributes
    attrs.rigid_body_type = "static"
    setattr(attrs, prop, value)
    setattr(attrs, other_prop, "f0")
    output = tmp_path / "invalid_mask.i3d"

    outcome = pytest.raises(RuntimeError, match=rf"{prop}.*{diagnostic}") if level == logging.ERROR else nullcontext()
    with outcome:
        status = bpy.ops.export_scene.i3d(filepath=str(output), selection="ALL", binarize_i3d=False, copy_files=False)
        assert status == {"FINISHED"}

    assert any(
        record.levelno == level and prop in record.getMessage() and diagnostic in record.getMessage()
        for record in addon_log.records
    )
    node = ET.parse(output).getroot().find("Scene/Shape[@name='Body']")
    assert node is not None
    assert node.get("static") == "1"
    assert field not in node.attrib
    assert node.get(other_field) == "240"
