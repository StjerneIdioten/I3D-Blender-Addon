from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping, Sequence
from typing import TYPE_CHECKING

import bpy

from ..utility import sort_blender_objects_by_outliner_ordering

if TYPE_CHECKING:
    from .ctx import ExportContext


def build_object_roots(ctx: ExportContext, objects: Iterable[bpy.types.Object]) -> None:
    """Build IR from the given objects, filtering to root objects only.

    Objects whose parents are not in the provided object set are treated as roots
    and traversed with their full child hierarchies.
    """
    object_set = set(objects)
    roots = _sorted_objects(obj for obj in object_set if object_set.isdisjoint(_iter_parents(obj)))
    has_included_roots = any(not obj.i3d_attributes.exclude_from_export for obj in roots)
    children_by_parent = _direct_children_by_parent() if has_included_roots else {}
    traversal = _Traversal(ctx)

    for root in roots:
        traversal.walk_object(root, parent_id=None, children_by_parent=children_by_parent)


def build_selected_roots(ctx: ExportContext, selected_objects: Sequence[bpy.types.Object]) -> None:
    """Build IR from selected objects, preserving nearest selected parent relationships."""
    roots, children_by_parent = _scoped_object_tree(selected_objects)
    traversal = _Traversal(ctx)

    for root in _sorted_objects(roots):
        traversal.walk_object(root, parent_id=None, children_by_parent=children_by_parent)


def add_collection_tree(
    ctx: ExportContext, collection: bpy.types.Collection, parent_id: int | None, *, emit_self: bool = True
) -> None:
    """Add objects from the collection subtree using only its members as exported parents."""
    _Traversal(ctx).walk_collection_scope(collection, parent_id, emit_self=emit_self)


def _iter_parents(obj: bpy.types.Object) -> Iterator[bpy.types.Object]:
    parent = obj.parent
    while parent is not None:
        yield parent
        parent = parent.parent


def _direct_children_by_parent() -> dict[bpy.types.Object, list[bpy.types.Object]]:
    """Index file-wide parent links in the same order as Object.children."""
    children: defaultdict[bpy.types.Object, list[bpy.types.Object]] = defaultdict(list)
    for obj in bpy.data.objects:
        if (parent := obj.parent) is not None:
            children[parent].append(obj)
    return children


def _scoped_object_tree(
    objects: Sequence[bpy.types.Object], *, prune_excluded_outside_scope: bool = False
) -> tuple[list[bpy.types.Object], dict[bpy.types.Object, list[bpy.types.Object]]]:
    """Index objects under their nearest in-scope ancestor."""
    members = set(objects)
    children_by_parent: defaultdict[bpy.types.Object, list[bpy.types.Object]] = defaultdict(list)
    roots: list[bpy.types.Object] = []

    for obj in objects:
        for parent in _iter_parents(obj):
            if parent in members:
                children_by_parent[parent].append(obj)
                break
            # Collection traversal used to visit these parents and prune their branches.
            if prune_excluded_outside_scope and parent.i3d_attributes.exclude_from_export:
                break
        else:
            roots.append(obj)

    return roots, children_by_parent


def _ordered_collection_entries(
    collection: bpy.types.Collection, roots: set[bpy.types.Object]
) -> Iterator[bpy.types.Collection | bpy.types.Object]:
    """Yield subcollections in link order, followed by naturally sorted object roots."""
    yield from collection.children.values()
    # Each direct link to a root keeps its occurrence in the collection hierarchy.
    yield from _sorted_objects(obj for obj in collection.objects if obj in roots)


def _sorted_objects(objects: Iterable[bpy.types.Object]) -> list[bpy.types.Object]:
    return sort_blender_objects_by_outliner_ordering(list(objects))


class _Traversal:
    """Walk one export and reuse Blender datablock order across collection instances."""

    def __init__(self, ctx: ExportContext) -> None:
        self.ctx = ctx
        self._object_order: dict[bpy.types.Object, int] | None = None

    def walk_collection_scope(
        self,
        collection: bpy.types.Collection,
        parent_id: int | None,
        *,
        emit_self: bool,
        instance_owner_id: int | None = None,
    ) -> None:
        members = tuple(collection.all_objects)
        roots, children_by_parent = _scoped_object_tree(members, prune_excluded_outside_scope=True)
        root_objects = set(roots)
        for children in children_by_parent.values():
            self._restore_datablock_order(children)
        keep_collections = self.ctx.setting("keep_collections_as_transformgroups", False)

        def walk_collection(current: bpy.types.Collection, parent_id: int | None, *, emit: bool = True) -> None:
            contents_parent_id = parent_id
            if emit and keep_collections:
                contents_parent_id = self.ctx.builder.add_collection(
                    current, parent_id=parent_id, instance_owner_id=instance_owner_id
                )

            for entry in _ordered_collection_entries(current, root_objects):
                if isinstance(entry, bpy.types.Collection):
                    walk_collection(entry, contents_parent_id)
                else:
                    self.walk_object(
                        entry,
                        contents_parent_id,
                        children_by_parent=children_by_parent,
                        instance_owner_id=instance_owner_id,
                    )

        walk_collection(collection, parent_id, emit=emit_self)

    def walk_object(
        self,
        obj: bpy.types.Object,
        parent_id: int | None,
        *,
        children_by_parent: Mapping[bpy.types.Object, Sequence[bpy.types.Object]],
        instance_owner_id: int | None = None,
    ) -> None:
        if obj.i3d_attributes.exclude_from_export:
            self.ctx.ctx_logger(name="export", object_name=obj.name, prefix="traverse").debug("Excluded from export")
            return

        node_id = self.ctx.builder.add_object(obj, parent_id=parent_id, instance_owner_id=instance_owner_id)
        if (collection := obj.instance_collection) is not None and obj.instance_type == "COLLECTION":
            self.walk_collection_scope(collection, node_id, emit_self=False, instance_owner_id=node_id)

        for child in _sorted_objects(children_by_parent.get(obj, ())):
            self.walk_object(child, node_id, children_by_parent=children_by_parent, instance_owner_id=instance_owner_id)

    def _restore_datablock_order(self, children: list[bpy.types.Object]) -> None:
        if len(children) < 2:
            return
        if self._object_order is None:
            # Object.children used datablock order for ties in the stable natural sort.
            self._object_order = {obj: index for index, obj in enumerate(bpy.data.objects)}
        children.sort(key=self._object_order.__getitem__)
