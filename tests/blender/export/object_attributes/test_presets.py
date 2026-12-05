"""Object preset membership and round trips through Blender's preset operators."""

from pathlib import Path

import bpy
import pytest

COMMON_PROPERTIES = {"locked_group", "clip_distance", "min_clip_distance", "object_mask"}
MESH_PROPERTIES = {
    "rigid_body_type",
    "collision",
    "collision_filter_group",
    "collision_filter_mask",
    "compound",
    "trigger",
    "restitution",
    "static_friction",
    "dynamic_friction",
    "linear_damping",
    "angular_damping",
    "density",
    "solver_iteration_count",
    "split_type",
    "split_uvs",
}
EMPTY_PROPERTIES = {
    "lod_distances",
    "lod_blending",
    "use_parent",
    "minute_of_day_start",
    "minute_of_day_end",
    "day_of_year_start",
    "day_of_year_end",
    "weather_required_mask",
    "weather_prevent_mask",
    "viewer_spaciality_required_mask",
    "viewer_spaciality_prevent_mask",
    "render_invisible",
    "visible_shader_parameter",
    "joint",
    "projection",
    "projection_distance",
    "projection_angle",
    "x_axis_drive",
    "y_axis_drive",
    "z_axis_drive",
    "drive_position",
    "drive_force_limit",
    "drive_spring",
    "drive_damping",
    "breakable_joint",
    "joint_break_force",
    "joint_break_torque",
}
PRESET_PANEL = "I3D_IO_PT_Object_Presets"


@pytest.fixture
def save_object_preset(tmp_path, monkeypatch):
    def user_resource(resource_type, *, path, create):
        assert resource_type == "SCRIPTS"
        preset_dir = tmp_path / path
        if create:
            preset_dir.mkdir(parents=True, exist_ok=True)
        return str(preset_dir)

    panel = getattr(bpy.types, PRESET_PANEL)
    monkeypatch.setattr(panel, "bl_label", panel.bl_label)

    def save(obj):
        bpy.context.view_layer.objects.active = obj
        with monkeypatch.context() as patch:
            patch.setattr(bpy.utils, "user_resource", user_resource)
            assert bpy.ops.i3dio.add_object_preset(name="Regression") == {"FINISHED"}
        path = tmp_path / "presets" / "i3dio" / "object" / obj.type.lower() / "regression.py"
        assert path.is_file()
        return path

    return save


@pytest.mark.parametrize(
    ("object_type", "type_properties", "data_properties"),
    [
        ("EMPTY", EMPTY_PROPERTIES, set()),
        ("MESH", MESH_PROPERTIES, {"casts_shadows", "non_renderable", "vertex_compression_range"}),
        ("LIGHT", set(), {"color", "color_tracking", "range", "range_tracking"}),
    ],
    ids=["empty", "mesh", "light"],
)
def test_object_preset_saves_existing_property_membership(
    object_type, type_properties, data_properties, make_object, save_object_preset
):
    path = save_object_preset(make_object("Preset", object_type))
    object_prefix = "bpy.context.object.i3d_attributes."
    data_prefix = "bpy.context.object.data.i3d_attributes."
    assignments = {line.partition(" = ")[0] for line in path.read_text(encoding="utf-8").splitlines()}
    assert {name.removeprefix(object_prefix) for name in assignments if name.startswith(object_prefix)} == (
        COMMON_PROPERTIES | type_properties
    )
    saved_data = {name.removeprefix(data_prefix) for name in assignments if name.startswith(data_prefix)}
    assert bool(saved_data) == bool(data_properties)
    assert data_properties <= saved_data


def test_preset_restores_physics_values_saved_while_body_is_disabled(make_object, export_node, save_object_preset):
    obj = make_object("Preset", "MESH")
    attrs = obj.i3d_attributes
    attrs.clip_distance = 75
    attrs.compound = True
    attrs.density = 2.5
    obj.data.i3d_attributes.non_renderable = True
    path = save_object_preset(obj)

    attrs.clip_distance = 125
    attrs.rigid_body_type = "dynamic"
    attrs.compound = False
    attrs.density = 1
    obj.data.i3d_attributes.non_renderable = False
    assert bpy.ops.script.execute_preset(filepath=str(path), menu_idname=PRESET_PANEL) == {"FINISHED"}

    restored = export_node(obj)
    assert float(restored.attrib["clipDistance"]) == pytest.approx(75)
    assert restored.get("nonRenderable") == "true"
    assert {"dynamic", "compound", "density"}.isdisjoint(restored.attrib)

    attrs.rigid_body_type = "dynamic"
    enabled = export_node(obj)
    assert enabled.get("dynamic") == "1"
    assert enabled.get("compound") == "true"
    assert float(enabled.attrib["density"]) == pytest.approx(2.5)


def test_bundled_vehicle_object_preset_exports_with_collision_filters(
    addon, collision_game_data, make_object, export_node, monkeypatch
):
    obj = make_object("Vehicle", "MESH")
    bpy.context.view_layer.objects.active = obj
    panel = getattr(bpy.types, PRESET_PANEL)
    monkeypatch.setattr(panel, "bl_label", panel.bl_label)
    path = Path(addon.__file__).parent / "presets/i3dio/object/mesh/Physics-VehicleCompound.py"
    assert bpy.ops.script.execute_preset(filepath=str(path), menu_idname=PRESET_PANEL) == {"FINISHED"}

    node = export_node(obj)
    assert node.get("dynamic") == "1"
    assert node.get("compound") == "true"
    assert node.get("collisionFilterGroup") == "8"
    assert node.get("collisionFilterMask") == "165"
    assert node.get("nonRenderable") == "true"
    assert float(node.attrib["clipDistance"]) == pytest.approx(300)
