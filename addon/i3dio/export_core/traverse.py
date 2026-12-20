from __future__ import annotations

from collections import defaultdict
from collections.abc import Container, Iterable, Iterator, Mapping, Sequence
from typing import TYPE_CHECKING

import bpy

from ..utility import sort_blender_objects_by_outliner_ordering as _sorted_objects

if TYPE_CHECKING:
    from .ctx import ExportContext


def build_object_roots(ctx: ExportContext, objects: Iterable[bpy.types.Object]) -> None:
    """Build IR from the given objects, filtering to root objects only.

    Objects with no ancestor in the provided object set are traversed with their
    full child hierarchies. Exclusion is handled during traversal.
    """
    roots = _sorted_objects(_iter_object_roots(objects))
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


def _iter_object_roots(objects: Iterable[bpy.types.Object]) -> Iterator[bpy.types.Object]:
    # Keep input order for equal natural sort keys while indexing selected ancestors.
    members = dict.fromkeys(objects)
    omitted_ancestors: dict[bpy.types.Object, bpy.types.Object | None] = {}
    for obj in members:
        parent = obj.parent
        if parent is None or (
            parent not in members and _find_scope_ancestor(parent, members, omitted_ancestors) is None
        ):
            yield obj


def _find_scope_ancestor(
    parent: bpy.types.Object,
    members: Container[bpy.types.Object],
    omitted_ancestors: dict[bpy.types.Object, bpy.types.Object | None],
    *,
    prune_excluded_outside_scope: bool = False,
) -> bpy.types.Object | None:
    """Resolve an omitted parent to a scope member, an exclusion boundary, or None."""
    path = []
    while True:
        if parent in omitted_ancestors:
            ancestor = omitted_ancestors[parent]
            break
        path.append(parent)
        if prune_excluded_outside_scope and parent.i3d_attributes.exclude_from_export:
            ancestor = parent
            break
        ancestor = parent.parent
        if ancestor is None or ancestor in members:
            break
        parent = ancestor

    # Every omitted object on this path stops at the same ancestor.
    for obj in path:
        omitted_ancestors[obj] = ancestor
    return ancestor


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
    omitted_ancestors: dict[bpy.types.Object, bpy.types.Object | None] = {}
    children_by_parent: defaultdict[bpy.types.Object, list[bpy.types.Object]] = defaultdict(list)
    roots: list[bpy.types.Object] = []

    for obj in objects:
        parent = obj.parent
        if parent is not None and parent not in members:
            parent = _find_scope_ancestor(
                parent, members, omitted_ancestors, prune_excluded_outside_scope=prune_excluded_outside_scope
            )
            if prune_excluded_outside_scope and parent is not None and parent not in members:
                continue
        if parent is None:
            roots.append(obj)
        else:
            children_by_parent[parent].append(obj)

    return roots, children_by_parent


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

            for child_collection in current.children.values():
                walk_collection(child_collection, contents_parent_id)
            for root in _sorted_objects(obj for obj in current.objects if obj in root_objects):
                if instance_owner_id is not None:
                    # The first link claims this root and its object subtree for this expansion.
                    root_objects.remove(root)
                self.walk_object(
                    root,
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

        if children := children_by_parent.get(obj):
            for child in _sorted_objects(children):
                self.walk_object(
                    child, node_id, children_by_parent=children_by_parent, instance_owner_id=instance_owner_id
                )

    def _restore_datablock_order(self, children: list[bpy.types.Object]) -> None:
        if len(children) < 2:
            return
        if self._object_order is None:
            # Object.children used datablock order for ties in the stable natural sort.
            self._object_order = {obj: index for index, obj in enumerate(bpy.data.objects)}
        children.sort(key=self._object_order.__getitem__)
