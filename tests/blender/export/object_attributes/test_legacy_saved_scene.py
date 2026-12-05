"""Load and export object RNA values saved with the pre-extraction add-on."""

import xml.etree.ElementTree as ET
from pathlib import Path

import bpy
import pytest

STORED_ATTRIBUTES = {
    "LODGroup": {
        "locked_group": True,
        "lod_distances": (0, 25, 80, 150),
        "lod_blending": False,
        "clip_distance": 600.0,
        "min_clip_distance": 2.0,
        "object_mask": "0x400",
        "use_parent": False,
        "minute_of_day_start": 480,
        "weather_required_mask": "408",
        "visible_shader_parameter": 0.625,
        "joint": True,
        "projection": True,
        "x_axis_drive": True,
        "drive_spring": 2.5,
    },
    "InheritedGroup": {
        "use_parent": True,
        "minute_of_day_end": 720,
        "weather_prevent_mask": "101",
        "joint": False,
        "projection": True,
        "drive_spring": 3.5,
    },
    "StaticTree": {
        "visibility_tracking": True,
        "visibility": True,
        "rigid_body_type": "static",
        "collision_filter_group": "0x2a",
        "collision_filter_mask": "8000000f",
        "restitution": 0.25,
        "compound": True,
        "split_type": 21,
        "split_uvs": (0.125, 0.25, 0.75, 0.875, 2.5),
    },
    "DynamicBody": {
        "rigid_body_type": "dynamic",
        "compound": True,
        "collision_filter_group": "8",
        "collision_filter_mask": "a5",
        "density": 2.5,
        "split_type": 43,
        "split_uvs": (0.25, 0.25, 0.75, 0.75, 3.0),
    },
    "InactiveBody": {
        "rigid_body_type": "none",
        "collision": False,
        "collision_filter_group": "40",
        "collision_filter_mask": "8",
        "trigger": True,
    },
    "ManualLight": {"visibility_tracking": False, "visibility": False, "clip_distance": 75.0},
}

ACTIVE_ATTRIBUTES = {
    "LODGroup": {
        "lockedgroup",
        "lodDistance",
        "lodBlending",
        "clipDistance",
        "minClipDistance",
        "objectMask",
        "useParent",
        "minuteOfDayStart",
        "weatherRequiredMask",
        "visibleShaderParameter",
        "joint",
        "projection",
        "xAxisDrive",
        "driveSpring",
    },
    "StaticTree": {
        "visibility",
        "static",
        "collisionFilterGroup",
        "collisionFilterMask",
        "restitution",
        "splitType",
        "splitUvs",
    },
    "DynamicBody": {"dynamic", "compound", "collisionFilterGroup", "collisionFilterMask", "density"},
    "ManualLight": {"visibility", "clipDistance"},
}

# Switch each object to a state where the fields the old exporter wrote are applicable again.
INACTIVE_ATTRIBUTES = {
    "StaticTree": ({"compound"}, {"rigid_body_type": "kinematic"}),
    "DynamicBody": ({"splitType", "splitUvs"}, {"rigid_body_type": "static"}),
    "InactiveBody": (
        {"collision", "collisionFilterGroup", "collisionFilterMask", "trigger"},
        {"rigid_body_type": "static"},
    ),
    "InheritedGroup": (
        {"minuteOfDayEnd", "weatherPreventMask", "projection", "driveSpring"},
        {"use_parent": False, "joint": True},
    ),
}

FLOAT_ATTRIBUTES = {
    "lodDistance",
    "clipDistance",
    "minClipDistance",
    "visibleShaderParameter",
    "driveSpring",
    "restitution",
    "splitUvs",
    "density",
}


def _scene_node(root, obj):
    tag = {"EMPTY": "TransformGroup", "MESH": "Shape", "LIGHT": "Light"}[obj.type]
    node = root.find(f"Scene//{tag}[@name='{obj.name}']")
    assert node is not None, f"Missing XML node for {obj.name}"
    return node


def _assert_reference_attributes(node, reference, keys):
    for key in sorted(keys):
        assert key in node.attrib, f"Missing {key} on {node.get('name')}"
        value, expected = node.attrib[key], reference.attrib[key]
        if key in FLOAT_ATTRIBUTES:
            assert [float(part) for part in value.split()] == pytest.approx(
                [float(part) for part in expected.split()]
            ), key
        else:
            assert value == expected, key


def test_legacy_saved_object_attributes_survive_load_and_export(load_blend, export_i3d):
    scene = load_blend("export/legacy_object_attributes.blend")
    assert bpy.data.version[:2] == (4, 5), "Keep the saved fixture compatible with Blender 4.5"
    assert scene.objects["StaticTree"].hide_render is True
    assert scene.objects["ManualLight"].hide_render is False
    for name, expected in STORED_ATTRIBUTES.items():
        attrs = scene.objects[name].i3d_attributes
        for key, value in expected.items():
            actual = getattr(attrs, key)
            if isinstance(value, tuple):
                actual = tuple(actual)
            assert actual == (pytest.approx(value) if isinstance(value, (float, tuple)) else value), f"{name}.{key}"

    reference = Path(__file__).resolve().parents[3] / "fixtures/export/legacy_object_attributes.i3d"
    legacy = ET.parse(reference).getroot()
    current = export_i3d().root
    for name, keys in ACTIVE_ATTRIBUTES.items():
        obj = scene.objects[name]
        _assert_reference_attributes(_scene_node(current, obj), _scene_node(legacy, obj), keys)
    for name, (keys, changes) in INACTIVE_ATTRIBUTES.items():
        obj = scene.objects[name]
        assert keys.isdisjoint(_scene_node(current, obj).attrib), name
        for key, value in changes.items():
            setattr(obj.i3d_attributes, key, value)

    # Re-export after editing only the requirements. The original stored values should become applicable.
    reenabled = export_i3d().root
    for name, (keys, _) in INACTIVE_ATTRIBUTES.items():
        obj = scene.objects[name]
        _assert_reference_attributes(_scene_node(reenabled, obj), _scene_node(legacy, obj), keys)
