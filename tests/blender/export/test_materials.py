"""Material attributes, slot names, and refraction in raw I3D exports."""

import bpy
import pytest


@pytest.fixture
def material(empty_scene):
    mesh = bpy.data.meshes.new("Triangle")
    mesh.from_pydata([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [], [(0, 1, 2)])
    empty_scene.collection.objects.link(bpy.data.objects.new("Triangle", mesh))
    material = bpy.data.materials.new("TestMaterial")
    mesh.materials.append(material)
    return material


@pytest.fixture
def refractive_material(material, addon, game_file, monkeypatch):
    game_file("data/shaders/oceanShader.xml", "<CustomShader />")
    game_file("data/shaders/opaqueShader.xml", "<CustomShader />")
    registry = addon.shaders.registry
    monkeypatch.setattr(registry, "SHADERS_GAME", {})
    registry.populate_game_shaders()

    attrs = material.i3d_attributes
    attrs.shader_name = "oceanShader"
    attrs.refraction_map = True
    attrs.light_absorbance = 0.75
    attrs.refraction_bump_scale = 0.25
    attrs.refraction_with_ssr_data = True
    return material


def _material_xml(result, material):
    element = result.root.find(f"Materials/Material[@name='{material.name}']")
    assert element is not None, f"Missing exported material {material.name}"
    return element


def _assert_configured_refraction(material_xml):
    refraction = material_xml.find("Refractionmap")
    assert refraction is not None
    assert float(refraction.attrib["coeff"]) == pytest.approx(0.75)
    assert float(refraction.attrib["bumpScale"]) == pytest.approx(0.25)
    assert refraction.get("withSSRData") == "true"
    assert "type" not in refraction.attrib


def test_default_material_attributes_are_omitted(material, export_i3d):
    element = _material_xml(export_i3d(), material)
    assert "alphaBlending" not in element.attrib
    assert "shadingRate" not in element.attrib
    assert element.find("Refractionmap") is None


def test_non_default_material_attributes_are_exported(material, export_i3d):
    material.i3d_attributes.alpha_blending = True
    material.i3d_attributes.shading_rate = "2x4"

    element = _material_xml(export_i3d(), material)
    assert element.get("alphaBlending") == "true"
    assert element.get("shadingRate") == "2x4"


@pytest.mark.parametrize(
    ("enabled", "slot_name", "expected"),
    [(False, "CustomSlot", None), (True, "CustomSlot", "CustomSlot"), (True, "", "TestMaterial")],
    ids=["disabled", "custom-name", "material-name-fallback"],
)
def test_material_slot_name_is_exported_on_subset(material, export_i3d, enabled, slot_name, expected):
    material.i3d_attributes.use_material_slot_name = enabled
    material.i3d_attributes.material_slot_name = slot_name

    subset = export_i3d().root.find("Shapes/IndexedTriangleSet/Subsets/Subset")
    assert subset is not None
    assert subset.get("materialSlotName") == expected


def test_enabled_refraction_exports_attributes(refractive_material, export_i3d):
    _assert_configured_refraction(_material_xml(export_i3d(), refractive_material))


@pytest.mark.parametrize(
    ("shader_name", "variation", "bump_scale", "with_ssr_data"),
    [
        ("puddleShader", "surfaceWetnessOpacity_vertexColor_alphaMap", 0.1, True),
        ("precipitationShader", "enableSplash_scaleOverLife", 0.05, False),
    ],
    ids=["puddles", "rain"],
)
def test_fs25_refraction_materials_export(
    material, addon, game_file, monkeypatch, export_i3d, shader_name, variation, bump_scale, with_ssr_data
):
    game_file(
        f"data/shaders/{shader_name}.xml",
        f'<CustomShader><Variations><Variation name="{variation}" /></Variations></CustomShader>',
    )
    registry = addon.shaders.registry
    monkeypatch.setattr(registry, "SHADERS_GAME", {})
    registry.populate_game_shaders()

    attrs = material.i3d_attributes
    attrs.shader_name = shader_name
    attrs.shader_variation_name = variation
    attrs.refraction_map = True
    attrs.light_absorbance = 1.0
    attrs.refraction_bump_scale = bump_scale
    attrs.refraction_with_ssr_data = with_ssr_data

    result = export_i3d()
    element = _material_xml(result, material)
    shader = result.root.find(f"Files/File[@fileId='{element.get('customShaderId')}']")
    assert shader is not None
    assert shader.get("filename") == f"$data/shaders/{shader_name}.xml"
    assert element.get("customShaderVariation") == variation
    refraction = element.find("Refractionmap")
    assert refraction is not None
    assert float(refraction.attrib["coeff"]) == pytest.approx(1.0)
    assert float(refraction.attrib["bumpScale"]) == pytest.approx(bump_scale)
    assert refraction.get("withSSRData") == ("true" if with_ssr_data else None)


def test_refraction_settings_survive_disabling_and_reenabling(refractive_material, export_i3d):
    attrs = refractive_material.i3d_attributes
    attrs.refraction_map = False
    assert _material_xml(export_i3d(), refractive_material).find("Refractionmap") is None

    attrs.refraction_map = True
    _assert_configured_refraction(_material_xml(export_i3d(), refractive_material))


def test_refraction_settings_survive_switching_to_unsupported_shader(refractive_material, export_i3d):
    attrs = refractive_material.i3d_attributes
    attrs.shader_name = "opaqueShader"
    assert attrs.refraction_map is True

    result = export_i3d()
    element = _material_xml(result, refractive_material)
    shader = result.root.find(f"Files/File[@fileId='{element.get('customShaderId')}']")
    assert shader is not None
    assert shader.get("filename") == "$data/shaders/opaqueShader.xml"
    assert element.find("Refractionmap") is None

    attrs.shader_name = "oceanShader"
    _assert_configured_refraction(_material_xml(export_i3d(), refractive_material))


def test_enabled_refraction_exports_empty_element_at_i3d_defaults(refractive_material, export_i3d):
    attrs = refractive_material.i3d_attributes
    attrs.light_absorbance = 0.0
    attrs.refraction_bump_scale = 0.5
    attrs.refraction_with_ssr_data = False

    refraction = _material_xml(export_i3d(), refractive_material).find("Refractionmap")
    assert refraction is not None
    assert refraction.attrib == {}
