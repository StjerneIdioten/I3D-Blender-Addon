"""Synthetic scene and collision data for object attribute exports."""

import bpy
import pytest


@pytest.fixture
def make_object(empty_scene):
    def create(name, object_type="EMPTY"):
        data = None
        if object_type == "MESH":
            data = bpy.data.meshes.new(name)
            data.from_pydata([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [], [(0, 1, 2)])
        elif object_type == "LIGHT":
            data = bpy.data.lights.new(name, type="POINT")
        obj = bpy.data.objects.new(name, data)
        empty_scene.collection.objects.link(obj)
        return obj

    return create


@pytest.fixture
def export_node(export_i3d):
    tags = {"EMPTY": "TransformGroup", "MESH": "Shape", "LIGHT": "Light"}

    def export(obj, **options):
        result = export_i3d(**options)
        path = f"Scene/{tags[obj.type]}[@name='{obj.name}']"
        node = result.root.find(path)
        assert node is not None, f"Missing {path} in {result.path}"
        return node

    return export


@pytest.fixture
def collision_game_data(addon, game_file, monkeypatch):
    game_file(
        "shared/collisionMaskFlags.xml",
        """<collisionMaskFlags>
  <flag name="BODY" bit="3" />
  <flag name="SENSOR" bit="6" />
  <preset name="VEHICLE">
    <group><flag name="BODY" /></group>
    <mask value="a5" />
  </preset>
</collisionMaskFlags>
""",
    )
    game_file(
        "shared/collisionMaskConversionRules.xml",
        """<collisionMaskConversionRules>
  <conversionRules>
    <rule maskOld="33">
      <output preset="VEHICLE" />
      <output isTrigger="true">
        <group><flag name="SENSOR" /></group>
        <mask><flag name="BODY" /></mask>
      </output>
    </rule>
  </conversionRules>
</collisionMaskConversionRules>
""",
    )
    collision_data = addon.collision_data
    monkeypatch.setitem(collision_data.COLLISIONS, "flags", {})
    monkeypatch.setitem(collision_data.COLLISIONS, "presets", {})
    monkeypatch.setitem(collision_data.COLLISIONS, "rules", [])
    monkeypatch.setattr(collision_data, "_COLLISION_PRESET_ENUM_ITEMS", [])
    collision_data.populate_collision_cache()
