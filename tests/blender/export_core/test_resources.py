"""Registration, deduplication, and lookup of export resources."""

import bpy
import pytest

# pyright: reportMissingImports=false


def test_file_registration_uses_both_path_and_kind(make_export_context):
    files = make_export_context().files
    first_path = "//textures/first.dds"
    second_path = "//textures/second.dds"

    first_image = files.add_image(first_path)
    assert files.add(kind="image", blender_path=first_path) == first_image
    second_image = files.add_image(second_path)
    shader = files.add_shader(first_path)
    assert files.add_shader(first_path) == shader

    assert (first_image, second_image, shader) == (1, 2, 3)
    entry = files.get_entry(shader)
    assert (entry.id, entry.kind, entry.blender_path) == (shader, "shader", first_path)
    assert [entry.id for entry in files.entries()] == [first_image, second_image, shader]


def test_resource_entries_iterate_in_numeric_id_order():
    from bl_ext.user_default.i3dio.export_core.resources.base import IdEntryTable

    table = IdEntryTable()
    table.register(key="first", entry_id=10, entry="First")
    table.register(key="second", entry_id=2, entry="Second")

    assert list(table.iter_items()) == [(2, "Second"), (10, "First")]
    assert table.entries() == ["Second", "First"]


def test_resource_registration_rejects_duplicate_keys_and_ids_without_overwriting():
    from bl_ext.user_default.i3dio.export_core.resources.base import IdEntryTable

    table = IdEntryTable()
    table.register(key="original", entry_id=1, entry="Original")

    with pytest.raises(ValueError, match="key is already registered"):
        table.register(key="original", entry_id=2, entry="Duplicate key")
    with pytest.raises(ValueError, match="entry ID is already registered"):
        table.register(key="other", entry_id=1, entry="Duplicate ID")

    assert table.get_id("original") == 1
    assert table.get_existing("original") == "Original"
    assert table.get_id("other") is None
    assert list(table.iter_items()) == [(1, "Original")]


def test_material_registration_uses_both_datablock_and_export_name(make_export_context):
    materials = make_export_context().materials
    first = bpy.data.materials.new("First")
    second = bpy.data.materials.new("Second")

    first_id = materials.get_or_add(first)
    assert materials.get_or_add(first) == first_id
    assert materials.get_or_add(first, export_name=first.name) == first_id
    first_alias = materials.get_or_add(first, export_name="Alias")
    assert materials.get_or_add(first, export_name="Alias") == first_alias
    second_alias = materials.get_or_add(second, export_name="Alias")

    assert (first_id, first_alias, second_alias) == (1, 2, 3)
    assert materials.get_entry(first_id).key.export_name == first.name
    assert materials.get_entry(first_alias).key.export_name == "Alias"
    assert materials.get_entry(first_alias).blender_material == first
    assert materials.get_entry(second_alias).blender_material == second


def test_default_material_is_lazy_and_leaves_blender_materials_alone(make_export_context):
    from bl_ext.user_default.i3dio.export_core.resources.materials import DEFAULT_MATERIAL_NAME

    existing = bpy.data.materials.new(DEFAULT_MATERIAL_NAME)
    existing.diffuse_color = (0.25, 0.5, 0.75, 1.0)
    datablocks = tuple(bpy.data.materials)
    materials = make_export_context().materials

    assert materials.entries() == []
    existing_id = materials.get_or_add(existing)
    default_id = materials.default_id

    assert (existing_id, default_id) == (1, 2)
    assert materials.default_id == materials.get_or_add(None) == default_id
    assert len(materials) == 2
    default = materials.get_entry(default_id)
    assert default.key.export_name == DEFAULT_MATERIAL_NAME
    assert default.blender_material is None
    assert tuple(bpy.data.materials) == datablocks
    assert existing.name == DEFAULT_MATERIAL_NAME
    assert tuple(existing.diffuse_color) == (0.25, 0.5, 0.75, 1.0)


def test_default_material_does_not_create_blender_datablock(make_export_context):
    from bl_ext.user_default.i3dio.export_core.resources.materials import DEFAULT_MATERIAL_NAME

    materials = make_export_context().materials
    assert bpy.data.materials.get(DEFAULT_MATERIAL_NAME) is None

    default_id = materials.default_id

    assert materials.get_entry(default_id).blender_material is None
    assert bpy.data.materials.get(DEFAULT_MATERIAL_NAME) is None


def test_resource_tables_are_isolated_between_export_contexts(make_export_context):
    first = make_export_context()
    material = bpy.data.materials.new("Material")
    path = "//shared.dds"
    file_id = first.files.add_image(path)
    material_id = first.materials.get_or_add(material)

    second = make_export_context()
    assert second.files.entries() == []
    assert second.materials.entries() == []
    assert second.files.add_image(path) == file_id
    assert second.materials.get_or_add(material) == material_id
    assert second.files.get_entry(file_id) is not first.files.get_entry(file_id)
    assert second.materials.get_entry(material_id) is not first.materials.get_entry(material_id)
