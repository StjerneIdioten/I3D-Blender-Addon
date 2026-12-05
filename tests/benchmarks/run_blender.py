"""Benchmark the installed i3dio extension in Blender background mode."""

import argparse
import hashlib
import importlib
import json
import logging
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from pathlib import Path
from statistics import median
from time import perf_counter

import bpy
from addon_utils import module_bl_info
from bpy_extras.io_utils import axis_conversion

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from report import SCHEMA_VERSION, write_report  # noqa: E402
from scenes import SCENARIOS, WORKLOAD_VERSION, build_scene  # noqa: E402

ROOT = HERE.parents[1]
DEFAULT_OUTPUT = HERE.parent / ".results" / "benchmarks" / "latest.json"
EXTENSION = "bl_ext.user_default.i3dio"
MEASUREMENTS = {"legacy": "raw_i3d_export", "core": "traversal_resolution"}
MAPPING_PATH = ""
EXPORT_OPTIONS = {
    "selection": "ALL",
    "selection_traverse_children": False,
    "axis_forward": "-Z",
    "axis_up": "Y",
    "keep_collections_as_transformgroups": True,
    "apply_modifiers": True,
    "apply_unit_scale": True,
    "alphabetic_uvs": False,
    "vertex_color_override": "USE_MESH",
    "object_types_to_export": {"EMPTY", "MESH"},
    "features_to_export": {"MERGE_GROUPS"},
    "object_sorting_prefix": ":",
    "binarize_i3d": False,
    "copy_files": False,
    "verbose_output": False,
    "log_to_file": False,
    "validate_export_core": False,
}


def parse_args(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", action="append", choices=SCENARIOS, help="repeat to select scenarios (all)")
    parser.add_argument("--backend", choices=(*MEASUREMENTS, "both"), default="both")
    parser.add_argument("--empty-count", type=int, default=2000, help="number of Empty objects (default: 2000)")
    parser.add_argument("--cuts", type=int, default=31, help="cuts per original cube edge (default: 31)")
    parser.add_argument("--merge-cubes", type=int, default=4, help="cubes in the merge group (default: 4)")
    parser.add_argument("--warmups", type=int, default=1, help="unmeasured exports per case (default: 1)")
    parser.add_argument("--runs", type=int, default=5, help="measured exports per case (default: 5)")
    parser.add_argument(
        "--output", type=Path, default=DEFAULT_OUTPUT, help="JSON path (default: tests/.results/benchmarks/latest.json)"
    )
    parser.add_argument("--baseline", type=Path, help="optional benchmark JSON for the HTML comparison")
    args = parser.parse_args(argv)
    for name, minimum in {"empty_count": 1, "cuts": 1, "merge_cubes": 2, "warmups": 0, "runs": 1}.items():
        if getattr(args, name) < minimum:
            parser.error(f"--{name.replace('_', '-')} must be at least {minimum}")
    if args.output.suffix.lower() != ".json":
        parser.error("--output must have a .json extension")
    args.output = args.output.resolve()
    if args.baseline:
        args.baseline = args.baseline.resolve()
        if args.baseline in (args.output, args.output.with_suffix(".html").resolve()):
            parser.error("--baseline must be different from the JSON and HTML output paths")
    return args


def extension_digest(directory):
    digest = hashlib.sha256()
    filenames = sorted(path for path in directory.rglob("*.py") if "__pycache__" not in path.parts)
    for path in [directory / "blender_manifest.toml", *filenames]:
        digest.update(path.relative_to(directory).as_posix().encode())
        digest.update(b"\0")
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def environment(addon):
    def git(*args):
        return subprocess.check_output(
            ["git", "--no-optional-locks", "-C", str(ROOT), *args], stderr=subprocess.DEVNULL, timeout=5
        ).strip()

    installed_digest = extension_digest(Path(addon.__file__).parent)
    try:
        source_matches = installed_digest == extension_digest(ROOT / "addon" / "i3dio")
    except OSError:
        source_matches = None
    try:
        checkout_revision = git("rev-parse", "HEAD").decode("ascii")
        working_tree_dirty = bool(git("status", "--porcelain=v1", "--untracked-files=normal"))
        exporter_tree_dirty = bool(git("status", "--porcelain=v1", "--untracked-files=normal", "--", "addon/i3dio"))
    except (OSError, subprocess.SubprocessError):
        checkout_revision = working_tree_dirty = exporter_tree_dirty = None
    return {
        "blender_version": bpy.app.version_string,
        "blender_build": bpy.app.build_hash.decode("ascii"),
        "python_version": platform.python_version(),
        "os": platform.platform(),
        "architecture": platform.machine(),
        "cpu": platform.processor() or None,
        "logical_cpus": os.cpu_count(),
        "exporter_version": ".".join(map(str, module_bl_info(addon)["version"])),
        "exporter_revision": checkout_revision if source_matches else None,
        "exporter_tree_dirty": exporter_tree_dirty if source_matches else None,
        "checkout_revision": checkout_revision,
        "working_tree_dirty": working_tree_dirty,
        "installed_matches_checkout": source_matches,
        "installed_source_sha256": installed_digest,
    }


def validate_i3d(path, input_counts, parents, material_names):
    root = ET.parse(path).getroot()
    scene = root.find("Scene")
    if root.tag != "i3D" or scene is None:
        raise RuntimeError(f"Invalid raw I3D output in {path}")
    nodes = [node for node in scene.iter() if node.get("nodeId") is not None]
    actual_parents = {
        child.get("name"): parent.get("name")
        for parent in [scene, *nodes]
        for child in parent
        if child.get("nodeId") is not None
    }
    if len(nodes) != len(parents) or actual_parents != parents:
        raise RuntimeError("Raw I3D scene hierarchy differs from the benchmark input")

    shapes = root.findall("Shapes/IndexedTriangleSet")
    shape_nodes = [node for node in nodes if node.tag == "Shape"]
    expected_shapes = int(input_counts["mesh_objects"] > 0)
    if len(shapes) != expected_shapes or len(shape_nodes) != expected_shapes:
        raise RuntimeError(f"Expected {expected_shapes} raw I3D shapes, got {len(shapes)} definitions")
    if any(node.tag not in {"TransformGroup", "Shape"} for node in nodes):
        raise RuntimeError("Unexpected raw I3D scene node type")

    counts = {"scene_nodes": len(nodes), "shapes": len(shapes), "file_bytes": path.stat().st_size}
    materials = root.findall("Materials/Material")
    if len(materials) != len(material_names) or {material.get("name") for material in materials} != material_names:
        raise RuntimeError("Raw I3D material definitions differ from the used material slots")
    counts["materials"] = len(materials)
    if shapes:
        shape, node = shapes[0], shape_nodes[0]
        if node.get("name") != "Cube_00000" or node.get("shapeId") != shape.get("shapeId"):
            raise RuntimeError("Raw I3D shape reference does not match the expected cube")
        material_ids = node.get("materialIds", "").split()
        if len(material_ids) != len(materials) or set(material_ids) != {mat.get("materialId") for mat in materials}:
            raise RuntimeError("Raw I3D shape material references differ from the material definitions")
        for tag in ("Vertices", "Triangles", "Subsets"):
            element = shape.find(tag)
            if element is None or len(element) == 0 or len(element) != int(element.get("count", "-1")):
                raise RuntimeError(f"Invalid {tag} count in {path}")
            counts[tag.lower()] = len(element)
        if counts["triangles"] != input_counts["triangles"] or counts["subsets"] != len(materials):
            raise RuntimeError("Raw I3D triangle or subset counts differ from the benchmark input")
        vertices = shape.find("Vertices")
        uv_layers = {key for key in vertices.attrib if key.startswith("uv")}
        if vertices.get("normal") != "true" or uv_layers != {"uv0"} or vertices.get("uv0") != "true":
            raise RuntimeError("Raw I3D vertices must have normals and one UV layer")
        if "t0" not in vertices[0].attrib or vertices.get("color") == "true":
            raise RuntimeError("Raw I3D vertex attributes differ from the benchmark input")
        counts["uv_layers"] = len(uv_layers)
        counts["vertex_colors"] = int(vertices.get("color") == "true")
        bind_nodes = node.get("skinBindNodeIds", "").split()
        expected_binds = {item.get("nodeId") for item in nodes} if input_counts["merge_groups"] else set()
        if len(bind_nodes) != len(expected_binds) or set(bind_nodes) != expected_binds:
            raise RuntimeError("Raw I3D merge group does not bind every member")
        counts["skin_bind_nodes"] = len(bind_nodes)
    return counts


def validate_core(ctx, input_counts, parents):
    nodes = ctx.ir.scene_nodes
    actual_parents = {
        node.name: nodes[node.parent_id].name if node.parent_id is not None else None for node in nodes.values()
    }
    mesh_nodes = sum(node.source.object_type == "MESH" for node in nodes.values())
    if len(nodes) != len(parents) or actual_parents != parents or mesh_nodes != input_counts["mesh_objects"]:
        raise RuntimeError("Export core IR does not contain the expected scene hierarchy and mesh nodes")
    return {
        "ir_nodes": len(nodes),
        "ir_roots": sum(1 for _ in ctx.ir.iter_roots()),
        "ir_mesh_nodes": mesh_nodes,
        "ir_emitted_nodes": sum(node.emit for node in nodes.values()),
        "ir_unresolved_nodes": sum(node.kind.name == "UNRESOLVED" for node in nodes.values()),
    }


def benchmark(name, backend, parameters, workload, args, scratch, addon):
    input_counts, parents, material_names = workload
    capture_report = importlib.import_module(f"{EXTENSION}.export_report").capture_export_report
    details = {}
    if backend == "core":
        create_context = importlib.import_module(f"{EXTENSION}.export_core").ExportContext.create
        pipeline = importlib.import_module(f"{EXTENSION}.export_core.pipeline")
        collection_scope = importlib.import_module(f"{EXTENSION}.export_core.scope").CollectionScope
        phases = importlib.import_module(f"{EXTENSION}.export_core.resolve.runner").RESOLVE_PHASES
        details["resolve_passes"] = [f"{phase.name}.{step.name}" for phase in phases for step in phase.passes]
        scene = bpy.context.scene
        scope = collection_scope(scene.collection)
        depsgraph = bpy.context.evaluated_depsgraph_get()
        conversion = axis_conversion(
            to_forward=EXPORT_OPTIONS["axis_forward"], to_up=EXPORT_OPTIONS["axis_up"]
        ).to_4x4()

    timings = []
    output_counts = None
    for index in range(args.warmups + args.runs):
        output = scratch / name / backend / str(index + 1) / "scene.i3d"
        output.parent.mkdir(parents=True)
        with capture_report(addon.addon_logging.addon_logger) as report:
            if backend == "legacy":
                filepath = str(output)
                start = perf_counter()
                status = bpy.ops.export_scene.i3d(filepath=filepath, **EXPORT_OPTIONS)
                elapsed = perf_counter() - start
            else:
                ctx = create_context(
                    filepath=output,
                    depsgraph=depsgraph,
                    scene=scene,
                    conversion_matrix=conversion,
                    settings={**EXPORT_OPTIONS, "i3d_mapping_file_path": MAPPING_PATH},
                )
                start = perf_counter()
                pipeline.run_export(ctx, scope)
                elapsed = perf_counter() - start

        if report.has_errors:
            raise RuntimeError("; ".join(message.text for message in report.messages))
        if backend == "legacy":
            if status != {'FINISHED'} or not output.is_file():
                raise RuntimeError(f"Raw I3D export returned {status}, expected output at {output}")
            counts = validate_i3d(output, input_counts, parents, material_names)
        else:
            if output.exists():
                raise RuntimeError("The traversal and resolution measurement unexpectedly wrote an I3D file")
            counts = validate_core(ctx, input_counts, parents)
            del ctx
        if output_counts is not None and output_counts != counts:
            raise RuntimeError(f"Output complexity changed between runs: {output_counts} -> {counts}")
        if backend == "legacy":
            output.unlink()
        output_counts = counts
        if index >= args.warmups:
            timings.append(elapsed)

    result = {
        "scenario": name,
        "parameters": parameters,
        "backend": backend,
        "measurement": MEASUREMENTS[backend],
        "measurement_details": details,
        "input_counts": input_counts,
        "output_counts": output_counts,
        "timings_seconds": timings,
        "median_seconds": median(timings),
    }
    samples = ", ".join(f"{elapsed * 1000:.3f}" for elapsed in timings)
    print(
        f"{name} | {backend} / {result['measurement']} | median {result['median_seconds'] * 1000:.3f} ms "
        f"| samples (ms) {samples}",
        flush=True,
    )
    return result


def main(args):
    now = datetime.now(UTC)
    output = args.output
    report = output.with_suffix(".html")
    output.parent.mkdir(parents=True, exist_ok=True)
    scratch = Path(tempfile.mkdtemp(prefix="export-", dir=output.parent)).resolve()
    try:
        bpy.ops.preferences.addon_enable(module=EXTENSION)
        addon = importlib.import_module(EXTENSION)
        addon.addon_logging.addon_logger.removeHandler(addon.addon_logging.addon_console_handler)
        addon.addon_logging.addon_logger.addHandler(logging.NullHandler())
        prefs = bpy.context.preferences.addons[EXTENSION].preferences
        data = scratch / "game" / "data"
        (data / "shaders").mkdir(parents=True)
        (data.parent / "shared").mkdir()
        prefs.fs_data_path = str(data)
        prefs.i3d_converter_path = ""

        env = environment(addon)
        print(f"Blender {env['blender_version']} ({env['blender_build']}) | {args.warmups} warm-up, {args.runs} runs")
        results = []
        for name in dict.fromkeys(args.scenario or SCENARIOS):
            parameters = {"cuts": args.cuts}
            if name == "empty-hierarchy":
                parameters = {"empty_count": args.empty_count, "branching_factor": 4}
            if name == "merge-group":
                parameters["merge_cubes"] = args.merge_cubes
            workload = build_scene(name, parameters)
            bpy.context.scene.frame_set(0)
            bpy.context.scene.i3dio.i3d_mapping_file_path = MAPPING_PATH
            for backend in MEASUREMENTS if args.backend == "both" else (args.backend,):
                results.append(benchmark(name, backend, parameters, workload, args, scratch, addon))

        document = {
            "schema_version": SCHEMA_VERSION,
            "workload_version": WORKLOAD_VERSION,
            "created_at_utc": now.isoformat(),
            "environment": env,
            "export_settings": {
                **{key: sorted(value) if isinstance(value, set) else value for key, value in EXPORT_OPTIONS.items()},
                "i3d_mapping_file_path": MAPPING_PATH,
            },
            "warmups": args.warmups,
            "runs": args.runs,
            "results": results,
        }
        pending_json = scratch / "results.json"
        pending_json.write_text(json.dumps(document, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        pending_html = write_report(pending_json, scratch / "report.html", args.baseline)
        pending_json.replace(output)
        pending_html.replace(report)
    except Exception:
        print(f"Benchmark diagnostics: {scratch}", file=sys.stderr, flush=True)
        raise
    else:
        if scratch.parent != output.parent:
            raise RuntimeError(f"Unexpected benchmark scratch location: {scratch}")
        shutil.rmtree(scratch)
    print(f"JSON: {output}\nHTML: {report}", flush=True)


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    main(parse_args(argv))
