from __future__ import annotations

from typing import TYPE_CHECKING

from ...constants import I3D_FILE_EXT
from ..ir.node import (
    CameraPayload,
    LightPayload,
    NodeKind,
    ObjectSource,
    ReferencePayload,
    ShapePayload,
    TransformGroupPayload,
)

if TYPE_CHECKING:
    import bpy

    from ..ctx import ExportContext
    from ..ir.node import SceneNode


_OBJECT_PAYLOAD_TYPES = {
    "MESH": ShapePayload,
    "CURVE": ShapePayload,
    "EMPTY": TransformGroupPayload,
    "LIGHT": LightPayload,
    "CAMERA": CameraPayload,
    "ARMATURE": TransformGroupPayload,
}
_DEFAULT_OBJECT_TYPES = frozenset(_OBJECT_PAYLOAD_TYPES)


def classify_nodes(ctx: ExportContext) -> None:
    """Assign base payloads to unresolved object nodes."""
    enabled_types = ctx.setting("object_types_to_export", _DEFAULT_OBJECT_TYPES)
    for node in ctx.ir.scene_nodes.values():
        source = node.source
        if node.kind is not NodeKind.UNRESOLVED or not isinstance(source, ObjectSource):
            continue

        object_type = source.object_type or source.blender_ref.type
        if object_type not in enabled_types:
            node.payload = TransformGroupPayload()
        elif object_type == "EMPTY":
            node.payload = _classify_empty(ctx, node, source.blender_ref)
        else:
            node.payload = _OBJECT_PAYLOAD_TYPES.get(object_type, TransformGroupPayload)()


def _classify_empty(
    ctx: ExportContext, node: SceneNode, obj: bpy.types.Object
) -> ReferencePayload | TransformGroupPayload:
    # Reading an unset Blender pointer property creates its property group on the object.
    if not obj.is_property_set("i3d_reference"):
        return TransformGroupPayload()

    reference = obj.i3d_reference
    if not (path := reference.path):
        return TransformGroupPayload()
    if not path.lower().endswith(I3D_FILE_EXT):
        ctx.node_logger(node, prefix="resolve.kinds").warning(
            "Reference path %r does not end with %r. Exporting as a TransformGroup.", path, I3D_FILE_EXT
        )
        return TransformGroupPayload()

    return ReferencePayload(
        reference_path=path, runtime_loaded=reference.runtime_loaded, child_path=reference.child_path or None
    )
