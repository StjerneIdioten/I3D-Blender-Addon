"""Exercise file references through the legacy export operator."""

import errno
import os
import xml.etree.ElementTree as ET
from pathlib import Path

import bpy
import pytest


def _export(output, *, copy_files=False, file_structure="MODHUB"):
    return bpy.ops.export_scene.i3d(
        filepath=output.as_posix(),
        selection="ALL",
        binarize_i3d=False,
        copy_files=copy_files,
        file_structure=file_structure,
        log_to_file=False,
        verbose_output=False,
    )


def _files(root):
    return {node.get("fileId"): node.get("filename") for node in root.findall("./Files/File")}


def _make_image_material(path, name):
    path.parent.mkdir(parents=True, exist_ok=True)
    image = bpy.data.images.new(name, width=2, height=2)
    image.filepath_raw = str(path)
    image.file_format = "PNG"
    image.save()
    bpy.data.images.remove(image)
    image = bpy.data.images.load(str(path))

    material = bpy.data.materials.new(name)
    if material.node_tree is None:
        material.use_nodes = True
    texture = material.node_tree.nodes.new("ShaderNodeTexImage")
    texture.image = image
    principled = material.node_tree.nodes["Principled BSDF"]
    material.node_tree.links.new(texture.outputs["Color"], principled.inputs["Base Color"])
    bpy.ops.mesh.primitive_cube_add()
    bpy.context.object.name = f"Cube {name}"
    bpy.context.object.data.materials.append(material)
    return material, image


def _add_reference(name, path):
    obj = bpy.data.objects.new(name, None)
    obj.i3d_reference.path = path
    bpy.context.scene.collection.objects.link(obj)


def _make_blend(blend, label):
    directory = blend.parent
    image_path = directory / "textures" / "image.png"
    material, image = _make_image_material(image_path, label)
    image.filepath = "//textures/image.png"

    override_path = directory / "textures" / "override.dds"
    override_path.write_bytes(label.encode())
    attrs = material.i3d_attributes
    attrs.shader_name = "foundationShader"
    attrs.shader_material_params["testGain"] = [0.75]
    slot = attrs.shader_material_textures.add()
    slot.name = "diffuseOverride"
    slot.source = "//textures/override.dds"

    reference_path = directory / "assets" / "part.i3d"
    reference_path.parent.mkdir()
    reference_path.write_text("<i3D version='1.6'/>", encoding="utf-8")
    _add_reference(f"Reference {label}", "//assets/part.i3d")
    bpy.ops.wm.save_as_mainfile(filepath=str(blend), relative_remap=False)
    return {"reference": reference_path, "Texture": image_path, "Custommap": override_path}


@pytest.mark.parametrize("indirect", [False, True], ids=["direct", "indirect"])
def test_local_and_linked_references_preserve_the_blend_layout(addon, game_file, tmp_path, monkeypatch, indirect):
    game_file(
        "data/shaders/foundationShader.xml",
        '<CustomShader><Parameters><Parameter name="testGain" type="float" defaultValue="0.25" />'
        '</Parameters></CustomShader>',
    )
    registry = addon.shaders.registry
    monkeypatch.setattr(registry, "SHADERS_GAME", {})
    registry.populate_game_shaders()

    library = tmp_path / "library" / "source.blend"
    linked_paths = _make_blend(library, "Linked")
    if indirect:
        bpy.ops.wm.read_homefile(use_empty=True, use_factory_startup=True)
        collection = bpy.data.collections.new("Intermediate")
        bpy.context.scene.collection.children.link(collection)
        intermediate = tmp_path / "bridge" / "intermediate.blend"
        intermediate.parent.mkdir()
        bpy.ops.wm.save_as_mainfile(filepath=str(intermediate))
        with bpy.data.libraries.load(str(library), link=True, relative=True) as (source, target):
            target.objects = source.objects
        for obj in target.objects:
            collection.objects.link(obj)
        bpy.ops.wm.save_as_mainfile(filepath=str(intermediate))

    bpy.ops.wm.read_homefile(use_empty=True, use_factory_startup=True)
    registry.populate_game_shaders()
    blend_dir = tmp_path / "author"
    local_paths = _make_blend(blend_dir / "source.blend", "Local")
    if indirect:
        with bpy.data.libraries.load(str(intermediate), link=True, relative=True) as (source, target):
            target.collections = source.collections
        (collection,) = target.collections
        bpy.context.scene.collection.children.link(collection)
        assert all(obj.is_library_indirect for obj in collection.objects)
    else:
        with bpy.data.libraries.load(str(library), link=True, relative=True) as (source, target):
            target.objects = source.objects
        for obj in target.objects:
            bpy.context.scene.collection.objects.link(obj)

    output = tmp_path / "mod" / "models" / "model.i3d"
    output.parent.mkdir(parents=True)
    assert _export(output) == {"FINISHED"}
    root = ET.parse(output).getroot()
    files = _files(root)
    resource_ids = set()
    for label, sources in (("Local", local_paths), ("Linked", linked_paths)):
        material = root.find(f"./Materials/Material[@name='{label}']")
        reference = root.find(f"./Scene/.//*[@name='Reference {label}']")
        ids = {
            "reference": reference.get("referenceId"),
            "Texture": material.find("Texture").get("fileId"),
            "Custommap": material.find("Custommap").get("fileId"),
        }
        assert material.find("CustomParameter[@name='testGain']").get("value") == "0.75"
        assert files[material.get("customShaderId")] == "$data/shaders/foundationShader.xml"
        for kind, path in sources.items():
            assert files[ids[kind]] == Path(os.path.relpath(path, blend_dir)).as_posix()
        resource_ids.update(ids.values())
    assert len(resource_ids) == 6


def test_local_references_to_the_same_path_share_a_file_id(game_data, tmp_path):
    resource = tmp_path / "assets" / "resource.i3d"
    resource.parent.mkdir()
    resource.write_text("<i3D version='1.6'/>", encoding="utf-8")
    bpy.ops.wm.save_as_mainfile(filepath=str(tmp_path / "scene.blend"))
    _add_reference("Relative", "//assets/resource.i3d")
    _add_reference("Relative again", bpy.path.relpath(str(resource)))
    _add_reference("Absolute", str(resource))

    output = tmp_path / "model.i3d"
    assert _export(output) == {"FINISHED"}
    root = ET.parse(output).getroot()
    ids = {node.get("name"): node.get("referenceId") for node in root.findall("./Scene/.//*[@referenceId]")}
    assert ids["Relative"] == ids["Relative again"] == ids["Absolute"]
    assert list(_files(root).values()) == ["assets/resource.i3d"]


def test_output_directory_alias_uses_native_relative_paths(game_data, tmp_path):
    source = tmp_path / "assets" / "part.i3d"
    source.parent.mkdir()
    source.write_text("<i3D version='1.6'/>", encoding="utf-8")
    _add_reference("Part", str(source))
    physical = tmp_path / "deploy" / "models"
    physical.mkdir(parents=True)
    alias = tmp_path / "alias"
    try:
        alias.symlink_to(physical, target_is_directory=True)
    except OSError as error:
        pytest.skip(f"Directory symlinks are unavailable: {error}")

    output = alias / "model.i3d"
    assert _export(output) == {"FINISHED"}
    (reference,) = _files(ET.parse(output).getroot()).values()
    assert reference == ("../assets/part.i3d" if os.name == "nt" else "../../assets/part.i3d")
    assert (alias / reference).samefile(source)


def test_legacy_copy_uses_authored_png_and_forward_slash_output_directory(game_data, tmp_path):
    assert not bpy.data.is_saved
    source = tmp_path / "author" / "image.png"
    _make_image_material(source, "Local")
    dds = source.with_suffix(".dds")
    dds.write_bytes(b"runtime DDS")
    output = tmp_path / "mod" / "models" / "model.i3d"
    output.parent.mkdir(parents=True)

    assert _export(output, copy_files=True) == {"FINISHED"}
    assert set(_files(ET.parse(output).getroot()).values()) == {"textures/image.png"}
    copied = output.parent / "textures" / source.name
    assert copied.read_bytes() == source.read_bytes()
    assert not copied.with_suffix(".dds").exists()
    assert dds.read_bytes() == b"runtime DDS"


def test_unsaved_blender_copy_layout_keeps_reference_in_place(game_data, addon_log, tmp_path):
    source = tmp_path / "sources" / "image.png"
    _make_image_material(source, "Local")
    output = tmp_path / "mod" / "model.i3d"
    output.parent.mkdir()

    assert _export(output, copy_files=True, file_structure="BLENDER") == {"FINISHED"}
    assert list(_files(ET.parse(output).getroot()).values()) == ["../sources/image.png"]
    assert list(output.parent.iterdir()) == [output]
    assert any("requires a saved blend file" in record.message for record in addon_log.records)


@pytest.mark.parametrize("relative", ["//asset.i3d", "asset.i3d"])
def test_legacy_unknown_relative_origin_reports_error(game_data, addon_log, tmp_path, relative):
    _add_reference("Relative without origin", relative)
    output = tmp_path / "model.i3d"
    with pytest.raises(RuntimeError, match="I3D Export Failed"):
        _export(output)
    errors = [str(record.exc_info[1]) for record in addon_log.records if record.exc_info]
    assert any("Use an absolute path or a // path from a saved blend file" in error for error in errors)
    assert not output.exists()


@pytest.mark.parametrize("authored", ["image.png", "//image.png"])
def test_unsaved_relative_image_path_does_not_invent_an_origin(game_data, addon_log, tmp_path, authored):
    _, image = _make_image_material(tmp_path / "image.png", "Local")
    assert not bpy.data.is_saved
    image.filepath = authored
    output = tmp_path / "model.i3d"

    with pytest.raises(RuntimeError, match="I3D Export Failed"):
        _export(output)
    errors = [str(record.exc_info[1]) for record in addon_log.records if record.exc_info]
    assert any("image.png" in error and "Use an absolute path" in error for error in errors)
    assert not output.exists()


@pytest.mark.parametrize("inaccessible", [False, True], ids=["missing", "inaccessible"])
def test_explicit_game_reference_survives_unavailable_game_data(
    game_data, addon_log, tmp_path, monkeypatch, inaccessible
):
    if inaccessible:
        stat = Path.stat

        def stat_with_inaccessible_data(path, *args, **kwargs):
            if path == game_data:
                raise PermissionError(errno.EACCES, "Game data directory is inaccessible", str(path))
            return stat(path, *args, **kwargs)

        monkeypatch.setattr(Path, "stat", stat_with_inaccessible_data)
    else:
        game_data.rmdir()

    _add_reference("Part", r"$data\assets\part.i3d")
    output = tmp_path / "model.i3d"

    assert _export(output, copy_files=True) == {"FINISHED"}
    assert list(_files(ET.parse(output).getroot()).values()) == ["$data/assets/part.i3d"]
    assert any("FS data folder is unavailable" in record.message for record in addon_log.records)


def test_unsaved_no_copy_export_references_the_absolute_source(export_i3d, addon_log, tmp_path):
    assert not bpy.data.is_saved
    source = tmp_path / "author" / "image.png"
    _make_image_material(source, "Local")
    source.with_suffix(".dds").write_bytes(b"runtime DDS")
    source.unlink()

    result = export_i3d()
    assert set(_files(result.root).values()) == {"author/image.png"}
    assert not any("The exported I3D may reference a missing file" in record.message for record in addon_log.records)
    assert not source.exists()


@pytest.mark.parametrize("prepared", [True, False], ids=["prepared-dds", "missing-target"])
def test_no_copy_texture_check_uses_the_exported_blend_layout(game_data, addon_log, tmp_path, prepared):
    project = tmp_path / "project"
    source = project / "shared" / "image.png"
    _, image = _make_image_material(source, "Local")
    original = source.read_bytes()
    blend_dir = project / "models"
    blend_dir.mkdir()
    bpy.ops.wm.save_as_mainfile(filepath=str(blend_dir / "scene.blend"), relative_remap=False)
    image.filepath = "//../shared/image.png"

    output_dir = tmp_path / "mod" / "models"
    output_dir.mkdir(parents=True)
    target = output_dir.parent / "shared" / "image.png"
    dds = target.with_suffix(".dds")
    if prepared:
        dds.parent.mkdir()
        dds.write_bytes(b"prepared DDS")

    output = output_dir / "model.i3d"
    assert _export(output) == {"FINISHED"}
    assert list(_files(ET.parse(output).getroot()).values()) == ["../shared/image.png"]
    warnings = [
        record.message
        for record in addon_log.records
        if "The exported I3D may reference a missing file" in record.message
    ]
    if prepared:
        assert not warnings
        assert dds.read_bytes() == b"prepared DDS"
    else:
        assert len(warnings) == 1
        assert "mod/models/../shared/image.png" in warnings[0]
    assert not target.exists()
    assert source.read_bytes() == original


def test_invalid_game_path_stops_legacy_export(game_file, addon_log, tmp_path):
    game_file("escape.i3d", "<i3D version='1.6'/>")
    _add_reference("Invalid", "$data/../escape.i3d")
    output = tmp_path / "out.i3d"

    with pytest.raises(RuntimeError, match="I3D Export Failed"):
        _export(output)
    assert any("contained within $data" in str(record.exc_info[1]) for record in addon_log.records if record.exc_info)
    assert not output.exists()
