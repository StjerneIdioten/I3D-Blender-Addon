"""Regenerate the legacy object scene and raw I3D reference (see tests/fixtures/README.md)."""

from pathlib import Path
from tempfile import TemporaryDirectory

import bpy

EXTENSION_MODULE = "bl_ext.user_default.i3dio"


def build():
    if bpy.app.version[:2] != (4, 5):
        raise SystemExit("Regenerate this fixture with Blender 4.5")

    bpy.ops.preferences.addon_enable(module=EXTENSION_MODULE)
    bpy.ops.wm.read_homefile(use_empty=True, use_factory_startup=True)
    scene = bpy.context.scene
    scene.name = "LegacyObjectAttributes"

    def add_object(name, data=None, *, parent=None, location=(0, 0, 0), hide_render=False, **attributes):
        obj = bpy.data.objects.new(name, data)
        scene.collection.objects.link(obj)
        obj.parent = parent
        obj.location = location
        obj.hide_render = hide_render
        for key, value in attributes.items():
            setattr(obj.i3d_attributes, key, value)
        return obj

    group = add_object(
        "LODGroup",
        locked_group=True,
        lod_distances=(0, 25, 80, 150),
        lod_blending=False,
        clip_distance=600,
        min_clip_distance=2,
        object_mask="0x400",
        use_parent=False,
        minute_of_day_start=480,
        weather_required_mask="408",
        visible_shader_parameter=0.625,
        joint=True,
        projection=True,
        x_axis_drive=True,
        drive_spring=2.5,
    )
    attrs_type = type(group.i3d_attributes)
    if attrs_type.__module__ != f"{EXTENSION_MODULE}.ui.object" or not hasattr(attrs_type, "i3d_map"):
        raise SystemExit("Install the pre-extraction add-on in the isolated Blender profile")

    # Headless RNA assignments preserve these settings even when their controls are inactive.
    add_object(
        "InheritedGroup",
        parent=group,
        use_parent=True,
        minute_of_day_end=720,
        weather_prevent_mask="101",
        joint=False,
        projection=True,
        drive_spring=3.5,
    )

    mesh = bpy.data.meshes.new("FixtureTriangle")
    mesh.from_pydata([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [], [(0, 1, 2)])
    mesh.materials.append(bpy.data.materials.new("FixtureMaterial"))
    add_object(
        "StaticTree",
        mesh,
        parent=group,
        hide_render=True,
        visibility_tracking=True,
        visibility=True,
        rigid_body_type="static",
        collision_filter_group="0x2a",
        collision_filter_mask="8000000f",
        restitution=0.25,
        compound=True,
        split_type=21,
        split_uvs=(0.125, 0.25, 0.75, 0.875, 2.5),
    )
    add_object(
        "DynamicBody",
        mesh,
        parent=group,
        location=(2, 0, 0),
        rigid_body_type="dynamic",
        compound=True,
        collision_filter_group="8",
        collision_filter_mask="a5",
        density=2.5,
        split_type=43,
        split_uvs=(0.25, 0.25, 0.75, 0.75, 3),
    )
    add_object(
        "InactiveBody",
        mesh,
        parent=group,
        location=(4, 0, 0),
        rigid_body_type="none",
        collision=False,
        collision_filter_group="40",
        collision_filter_mask="8",
        trigger=True,
    )
    light = bpy.data.lights.new("FixturePointLight", type="POINT")
    add_object(
        "ManualLight",
        light,
        parent=group,
        location=(0, 0, 2),
        visibility_tracking=False,
        visibility=False,
        clip_distance=75,
    )

    output = Path(__file__).resolve().with_name("legacy_object_attributes.blend")
    bpy.context.preferences.filepaths.save_version = 0
    assert bpy.ops.wm.save_as_mainfile(filepath=str(output), check_existing=False, compress=True) == {"FINISHED"}

    with TemporaryDirectory() as directory:
        data_path = Path(directory) / "data"
        (data_path / "shaders").mkdir(parents=True)
        prefs = bpy.context.preferences.addons[EXTENSION_MODULE].preferences
        prefs.fs_data_path = str(data_path)
        prefs.i3d_converter_path = ""
        assert bpy.ops.wm.open_mainfile(filepath=str(output), load_ui=False) == {"FINISHED"}
        reference = output.with_suffix(".i3d")
        assert bpy.ops.export_scene.i3d(
            filepath=str(reference),
            selection="ALL",
            binarize_i3d=False,
            copy_files=False,
            log_to_file=False,
            verbose_output=False,
        ) == {"FINISHED"}

    print(f"Created {output.name} and {reference.name} using Blender {bpy.app.version_string}")


if __name__ == "__main__":
    build()
