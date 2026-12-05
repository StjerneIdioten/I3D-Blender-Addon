"""Export existing object data after the registered .blend load migrations."""

import bpy
import pytest


def reopen_scene(tmp_path):
    filepath = str(tmp_path / "legacy.blend")
    assert bpy.ops.wm.save_as_mainfile(filepath=filepath) == {"FINISHED"}
    assert bpy.ops.wm.open_mainfile(filepath=filepath, load_ui=False) == {"FINISHED"}


def test_legacy_lod_distances_export_after_opening_blend(make_object, export_i3d, tmp_path):
    cases = {
        "Full": ("5 25 20 50", (0, 25, 25, 50)),
        "Short": ("5 12.5", (0, 12.5, 0, 0)),
        "Long": ("5 25 20 50 100", (0, 25, 25, 50)),
    }
    for name, (legacy, _) in cases.items():
        obj = make_object(name)
        obj["i3d_attributes"] = {"lod_distance": legacy}

    reopen_scene(tmp_path)
    result = export_i3d()
    for name, (_, expected) in cases.items():
        node = result.root.find(f"Scene/TransformGroup[@name='{name}']")
        assert node is not None
        assert [float(value) for value in node.attrib["lodDistance"].split()] == pytest.approx(expected)
        assert "lod_distance" not in bpy.data.objects[name].get("i3d_attributes", {})


def test_legacy_collision_mask_exports_after_opening_blend(collision_game_data, make_object, export_i3d, tmp_path):
    for name in ("Solid", "Sensor"):
        obj = make_object(name, "MESH")
        attrs = obj.i3d_attributes
        attrs.rigid_body_type = "static"
        attrs.trigger = name == "Sensor"
        attrs["collision_mask"] = "21"

    reopen_scene(tmp_path)
    result = export_i3d()
    expected = {"Solid": ("8", "165", None), "Sensor": ("64", "8", "true")}
    for name, filters in expected.items():
        node = result.root.find(f"Scene/Shape[@name='{name}']")
        assert node is not None
        assert (node.get("collisionFilterGroup"), node.get("collisionFilterMask"), node.get("trigger")) == filters
        assert "collisionMask" not in node.attrib
        assert "collision_mask" not in bpy.data.objects[name].i3d_attributes
