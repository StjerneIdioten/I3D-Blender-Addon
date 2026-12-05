"""General object attributes in raw I3D scene nodes."""

import pytest


@pytest.mark.parametrize("object_type", ["EMPTY", "MESH", "LIGHT"], ids=["transform-group", "shape", "light"])
def test_general_attributes_omit_defaults_and_use_current_values(object_type, make_object, export_node):
    obj = make_object("Object", object_type)
    attrs = obj.i3d_attributes
    defaults = export_node(obj, apply_modifiers=True)
    assert {"lockedgroup", "clipDistance", "minClipDistance", "objectMask"}.isdisjoint(defaults.attrib)

    attrs.locked_group = True
    attrs.clip_distance = 125.5
    attrs.min_clip_distance = 2.25
    attrs.object_mask = "0x8000000a"
    configured = export_node(obj, apply_modifiers=True)
    assert configured.get("lockedgroup") == "true"
    assert float(configured.attrib["clipDistance"]) == pytest.approx(125.5)
    assert float(configured.attrib["minClipDistance"]) == pytest.approx(2.25)
    assert configured.get("objectMask") == "2147483658"

    # Edit only I3D properties between exports, without explicitly refreshing the depsgraph.
    attrs.clip_distance = 250.5
    attrs.object_mask = "0"
    edited = export_node(obj, apply_modifiers=True)
    assert float(edited.attrib["clipDistance"]) == pytest.approx(250.5)
    assert "objectMask" not in edited.attrib


def test_lod_attributes_export_when_configured(make_object, export_node):
    obj = make_object("LOD")
    assert {"lodDistance", "lodBlending"}.isdisjoint(export_node(obj).attrib)

    obj.i3d_attributes.lod_distances = (0, 12.5, 50, 100)
    obj.i3d_attributes.lod_blending = False
    configured = export_node(obj)
    assert [float(value) for value in configured.attrib["lodDistance"].split()] == pytest.approx((0, 12.5, 50, 100))
    assert configured.get("lodBlending") == "false"


def test_visibility_uses_hide_render_until_tracking_is_disabled(make_object, export_node):
    obj = make_object("Visibility", "MESH")
    attrs = obj.i3d_attributes

    attrs.visibility = False
    assert "visibility" not in export_node(obj).attrib
    obj.hide_render = True
    assert export_node(obj).get("visibility") == "false"

    attrs.visibility_tracking = False
    attrs.visibility = True
    assert "visibility" not in export_node(obj).attrib
    obj.hide_render = False
    attrs.visibility = False
    assert export_node(obj).get("visibility") == "false"

    attrs.visibility_tracking = True
    assert "visibility" not in export_node(obj).attrib
