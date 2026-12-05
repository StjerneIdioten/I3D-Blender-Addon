# Exporter benchmarks

Build and install i3dio into an isolated Blender profile using the
[local Blender setup](../../TESTING.md#build-install-and-test-in-blender).
Keep the same `$blender` and `BLENDER_USER_RESOURCES` for the benchmark run.
The runner uses Blender's bundled Python and the installed extension.

From the repository root, run all four scenarios with both backends. The
defaults are one warm-up and five measured runs per case.

```powershell
& $blender --background --python-exit-code 1 --python tests/benchmarks/run_blender.py
```

Ordinary runs replace `tests/.results/benchmarks/latest.json` and `latest.html`.
Open the HTML directly in a browser. Use `--output` with a named JSON path to
keep a baseline. The report is written beside it with the same stem. The
`tests/.results/` directory is ignored by Git.

## Workloads

Use `--scenario` after Blender's `--` separator to select a workload. Repeat
the flag to select several workloads.

| Scenario | Workload | Complexity flags and defaults |
| --- | --- | --- |
| `empty-hierarchy` | Empty objects in a four-way parent hierarchy | `--empty-count 2000` |
| `single-material-cube` | Subdivided cube with one material | `--cuts 31` |
| `multi-material-cube` | Subdivided cube with two used materials and an unused third slot | `--cuts 31` |
| `merge-group` | One merge group of subdivided cubes with distinct transforms and material assignments | `--cuts 31 --merge-cubes 4` |

`--cuts` is the number of cuts along each original cube edge. Each cube
contains `12 * (cuts + 1)^2` triangles. This command runs a quick merge-group
check.

```powershell
& $blender --background --python-exit-code 1 --python tests/benchmarks/run_blender.py -- --scenario merge-group --cuts 3 --merge-cubes 2 --warmups 1 --runs 3
```

### Heavy mesh baseline

Use the multi-material cube with 255 cuts per edge for a heavy legacy baseline.
This produces 393,216 quads and 786,432 triangles, 64 times the triangle count of
the default cube. The generated cube has one UV layer, two used materials, and
a third slot with a material but no assigned faces. The raw export should have
two material subsets. The explicit UV layer is part of workload version 2.

```powershell
& $blender --background --python-exit-code 1 --python tests/benchmarks/run_blender.py -- --scenario multi-material-cube --backend legacy --cuts 255 --warmups 1 --runs 3 --output tests/.results/benchmarks/heavy-multi-material-255.json
```

The reference scene from PR #389 reaches the same triangle count per cube with
Catmull–Clark modifiers at viewport levels 6 and 2. Its cubes carry UVs and
assign one original face to an empty material slot. The scene also exercises
corner colors and custom normals on separate meshes. The benchmark generates
its dense geometry before timing and exercises export of positions, normals,
UVs, and material subsets. Timing a modifier workload would also depend on
when Blender evaluates the modifiers and interpolates the mesh data.

The separate `merge-group` case exercises transformed members, material subsets,
and skin bindings. Its triangle count scales with `--merge-cubes`. Heavy raw
exports use more memory during validation because the runner parses the complete
XML after timing.

## What is measured

`--backend legacy` times the normal Blender operator through complete raw I3D
generation and the XML file write. The run disables the converter, asset
copying, and export-log files. `--backend core` times the `export_core`
traversal and registered resolution passes with a fresh context prepared in
advance. Core currently produces an in-memory scene graph. The runner calls
the core pipeline directly because the operator's `validate_export_core`
option runs both paths in one export.

Scene generation, benchmark validation, and cleanup are outside the timing.
Each invocation uses a fresh scratch destination and deletes successful raw
exports after validation. On failure, the runner exits with a nonzero status
and prints the scratch directory for diagnosis.

## Compare results

Record a named baseline, then use the same workload flags, Blender build,
machine, output filesystem, and warm-up settings. Rebuild and reinstall the
extension after exporter changes.

```powershell
$baseline = 'tests/.results/benchmarks/before.json'
& $blender --background --python-exit-code 1 --python tests/benchmarks/run_blender.py -- --output $baseline
& $blender --background --python-exit-code 1 --python tests/benchmarks/run_blender.py -- --baseline $baseline
```

The comparison appears in `latest.html`. The report separates complete I3D
exports from traversal and resolution timings, and uses expandable sections
for samples, workload counts, environment information, and export settings.
To regenerate the report from saved results, use regular Python 3.11 or newer.

```powershell
python tests/benchmarks/report.py tests/.results/benchmarks/latest.json --baseline $baseline
```

A comparison requires the same scenario, backend, measurement type, workload
version, parameters, export settings, and complexity counts. Core also
requires matching resolution passes. XML byte length may vary across comparable
raw exports. The report explains skipped comparisons and flags differences in
Blender builds, hardware metadata, or run settings. Changes within ±5% are
labeled “Within tolerance”. This tolerance controls presentation. Performance
differences have no effect on exit status.

Local timings include effects from the Blender session and operating system
caches. Legacy includes XML writing, so storage and background activity can
affect its timings. The JSON records a fingerprint of the installed Python files
and manifest. It attributes the installation to the checkout's Git revision
when the files match and records the checkout's dirty status and the add-on
source's dirty status separately.
