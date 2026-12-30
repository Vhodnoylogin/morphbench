"""CLI client of the MorphBench facade.

COMMANDS stores untranslated help keys. Config selects the language before
argparse builds the parser, including help for withheld commands in catalogue_keys().
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

# A flat installation shares its native mb.py anchor with the ordinary CLI.
# Dispatch the host before stream setup, release imports or argument parsing; the
# updateable stdlib shim owns the same contract in flat and structured layouts.
if __name__ == "__main__" and sys.argv[1:2] == ["--launcher-host"]:
    import runpy
    _home = Path(os.path.abspath(__file__)).parent
    _shim = _home / "launcher/mb.py"
    if _home.name == "application" and _home.parent.name == "main":
        _shim = _home.parent / "launcher/mb.py"
    _host = runpy.run_path(str(_shim))
    raise SystemExit(_host["run_host"](_home, sys.argv[1:]))

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

# The release contract is checked before importing numpy/PyNifly or touching config.
# Source checkouts without release manifests retain their ordinary CLI behavior.
sys.dont_write_bytecode = True
sys.pycache_prefix = str(Path(os.path.abspath(__file__)).parent / ".morphbench-no-bytecode")
from mb_distribution import PackageError, message, startup  # noqa: E402
try:
    _installation_lease = startup(Path(os.path.abspath(__file__)).parent)
except (PackageError, OSError) as error:
    print(message(error, Path(__file__).resolve().parent) if isinstance(error, PackageError)
          else str(error), file=sys.stderr)
    raise SystemExit(2)
if _installation_lease is not None:
    import atexit
    atexit.register(_installation_lease.__exit__, None, None, None)

import errno                                  # noqa: E402

from morphbench import MorphBench            # noqa: E402
from morphbench.config import Config       # noqa: E402
from morphbench.common.i18n import t         # noqa: E402
from morphbench.common.journal import Journal, StreamSink   # noqa: E402
from morphbench.physics.havok import ppb  # noqa: E402
from morphbench.common import text  # noqa: E402

# Expected user errors share the HTTP layer's refusal semantics.
_REFUSALS = (ValueError, PermissionError, FileNotFoundError, FileExistsError, KeyError, RuntimeError)


def _bench(args, *, optional=False) -> MorphBench:
    """Open a mesh: by a path, or by an entry of the catalogue (`--entry`, `--root`)."""
    bench = MorphBench()
    entry = getattr(args, "entry", None)
    if entry is not None:
        key = int(entry) if str(entry).strip().isdigit() else entry
        bench.open_entry(key, getattr(args, "root", None))
    elif args.nif:
        bench.open(args.nif, args.tri)
    elif not getattr(args, "skeleton", None):
        if optional:
            return bench
        raise ValueError(t("cli.err.noMesh"))
    if getattr(args, "skeleton", None):
        bench.open_skeleton(args.skeleton)
    if getattr(args, "hkx", None):
        bench.open_ragdoll(args.hkx)
    bench.respect_file_visibility(bool(getattr(args, "respect_file_visibility", False)
                                      or getattr(args, "show_file_hidden", False)),
                                  bool(getattr(args, "show_file_hidden", False)))
    return bench


def _ragdoll_note(args, bench: MorphBench) -> None:
    """Say so when the capsules stand where the game may not stand them.

    Once per run and on stderr, so that `--json` stays what it was. The capsules are shown all
    the same: a guess that says it is a guess is more use than nothing to look at, and the
    usual cause - a skeleton.nif of one mod over a skeleton.hkx of another - is one --hkx away.
    """
    state = bench.ragdoll()
    if state is None or getattr(args, "ragdoll_noted", False):
        return
    args.ragdoll_noted = True
    if state["state"] == "read":
        if not state["unmatched"]:
            return
        message = t("cli.warn.ragdollUnmatched", file=state["file"],
                    bones=", ".join(state["unmatched"]))
    elif state["state"] == "unreadable":
        message = t("cli.warn.ragdollUnreadable", reason=state["reason"])
    elif state["file"]:
        message = t("cli.warn.ragdollAbsent", file=state["file"])
    else:
        return
    print("%s: %s" % (args.cmd, message), file=sys.stderr)


def _numbers(text: str, key: str, low: int, high: int) -> list[float]:
    """Comma-separated numbers from the value of a key; there must be between `low`
    and `high` of them."""
    try:
        values = [float(p) for p in str(text).split(",")]
    except ValueError:
        raise ValueError(t("cli.err.notNumbers", key=key, value=text))
    if not low <= len(values) <= high:
        raise ValueError(t("cli.err.wrongCount", key=key, got=len(values),
                           want=str(low) if low == high else t("cli.err.between",
                                                               low=low, high=high)))
    return values


def _col(name: str) -> str:
    """Heading of a column by key: the code names the column, the catalogue the word."""
    return t("cli.col." + name)


def _columns(*fields: str, **labels: str) -> list[tuple[str, str]]:
    """Default table headings to field names."""
    return [(field, _col(labels.get(field, field))) for field in fields]


def _yesno(value) -> str:
    return t("cli.yes") if value else t("cli.no")


def _out(args, data, columns=None, empty=None, *, render=None) -> int:
    """Write one successful command result. JSON bypasses all display formatting."""
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    elif columns is not None:
        print(text.table(data, columns, t("cli.empty.empty") if empty is None else empty))
    else:
        print(render(data) if render else data)
    return 0


def cmd_summary(args) -> int:
    return _out(args, _bench(args).summary(), render=text.summary)


def cmd_visibility(args) -> int:
    report = _bench(args).file_visibility()
    if args.json:
        return _out(args, report)
    def label(hidden):
        return t("visibility.unknown") if hidden is None else t("visibility.hidden") if hidden else t("visibility.visible")

    rows = [{"name": row["name"], "local": label(row["localHidden"]),
             "inherited": label(row["inheritedHidden"]), "file": label(row["effectiveHidden"]),
             "complete": _yesno(row["complete"]), "inspection": _yesno(row["inspectionVisible"])}
            for row in report["shapes"]]
    print(t("visibility.scope"))
    return _out(args, rows, [("name", t("visibility.colName")), ("local", t("visibility.colLocal")),
                            ("inherited", t("visibility.colInherited")), ("file", t("visibility.colFile")),
                            ("complete", t("visibility.colComplete")), ("inspection", t("visibility.colInspection"))])


def cmd_shapes(args) -> int:
    return _out(args, _bench(args).shapes(),
                _columns("name", "vertices", "triangles", "bones", "morphs", "bounds", name="shape"))


def cmd_bones(args) -> int:
    return _out(args, _bench(args).bones(args.shape, args.find),
                _columns("bone", "vertices"))


def cmd_morphs(args) -> int:
    return _out(args, _bench(args).morph_stats(args.morph, args.shape),
                _columns("shape", "morph", "vertices", "maxShift", "meanShift", "bounds", maxShift="max", meanShift="mean"))


def cmd_fields(args) -> int:
    """Edit a local field session. A recipe never overwrites an input file."""
    from morphbench.morphs.fields import read_recipe
    project = None
    measurement = any((args.shape, args.morph, args.reference, args.combine, args.section, args.sparse,
                       args.amount is not None, args.field_precision))
    if measurement and not (args.shape and args.morph):
        raise ValueError(t("cli.err.fieldsSelection"))
    if bool(args.package) != bool(args.title):
        raise ValueError(t("cli.err.fieldsOutputs"))
    weight = 100 if args.weight is None else args.weight
    uses_project = any((args.osp, args.project, args.preset, args.package, args.build_zip, args.field_precision,
                        args.check_build, args.weight is not None))
    if args.body_slide:
        if args.nif or args.tri or args.skeleton or args.hkx:
            raise ValueError(t("cli.err.fieldsSource"))
        bench = MorphBench()
        if not (uses_project or args.action or args.recipe or args.recipe_out or measurement):
            from morphbench.morphs.bodyslide import Library
            library = Library(args.body_slide, bench.env)
            return _out(args, library.presets() if args.presets else library.catalog())
        if args.presets or not (args.osp and args.project):
            raise ValueError(t("cli.err.fieldsSource"))
        project = bench.bodyslide(args.body_slide, args.osp, args.project)
        if args.preset:
            filename, sep, title = args.preset.partition("?")
            if not sep:
                raise ValueError(t("cli.err.fieldPreset"))
            project = project.with_preset(filename, title)
        editor = project.editor
    else:
        if uses_project or args.presets:
            raise ValueError(t("cli.err.fieldsSource"))
        editor = _bench(args).field_editor()
    if args.recipe:
        editor.replay(read_recipe(Path(args.recipe).read_bytes()))
    for action in args.action:
        editor.apply(read_recipe(action))
    report = {**editor.identity, "fields": {s: editor.names(s) for s in editor.meshes},
              "changed": list(editor.changed)}
    if args.preset:
        report["preset"] = project.preset
    if measurement:
        preview = project.preview if project else editor.preview
        options = {"precision": args.field_precision} if args.field_precision else {}
        report["metrics"] = preview(
            args.shape, args.morph, amount=1. if args.amount is None else args.amount,
            reference=args.reference, combine=args.combine, weight=weight if project else None, protection="joins",
            section=read_recipe(args.section) if args.section else None, **options)["metrics"]
        if options:
            report["fieldPrecision"] = args.field_precision
        if args.sparse:
            report["field"] = editor.get(args.shape, args.morph)
    if args.check_build:
        bench.open(args.check_build, skeleton="")
        report["build"] = project.compare_trip(bench, weight)
    outputs = [Path(p) for p in (args.package, args.recipe_out, args.build_zip) if p]
    if len({p.resolve() for p in outputs}) != len(outputs) or any(
            os.path.lexists(p) or not p.parent.is_dir() for p in outputs):
        raise ValueError(t("cli.err.fieldsOutputs"))
    if args.package or args.build_zip:
        from morphbench.morphs.bodyslide_library import export_zip, zip_target
        for path in (args.package, args.build_zip):
            if path:
                zip_target(project.roots, path)
        overlay = project.archive(args.title) if args.package else None
        if args.build_zip:
            build = project.build()
            report["batch"] = build.report
            report["buildZip"] = str(build.export(args.build_zip))
        if overlay:
            report["package"] = str(export_zip(project.roots, args.package, overlay))
    if args.recipe_out:
        editor.check_files()
        content = _json_document(editor.recipe())
        with Path(args.recipe_out).open("xb") as stream:
            stream.write(content)
    return _out(args, report, render=lambda data: json.dumps(data, ensure_ascii=False, indent=2))


def cmd_empty(args) -> int:
    rows = _bench(args).empty_morphs()
    return _out(args, rows, _columns("shape", "morph"), t("cli.empty.noEmptyMorphs"))


def cmd_missing(args) -> int:
    rows = _bench(args).missing_morphs(args.names)
    if args.json:
        print(json.dumps(rows, ensure_ascii=False))
    elif rows:
        print(t("cli.msg.notInFile", names=", ".join(rows)))
    else:
        print(t("cli.msg.allPresent"))
    return 0


def _sliders(bench: MorphBench, pairs) -> None:
    """Append fresh names together. On error replay in order for the first diagnostic."""
    def parsed():
        for pair in pairs:
            name, _, value = pair.partition("=")
            try:
                amount = float(value)
            except ValueError:
                raise ValueError(t("cli.err.sliderPair", value=pair)) from None
            yield name.strip(), amount

    if not pairs:
        return
    if isinstance(pairs, (list, tuple)) and len(pairs) > 1 and not bench.sliders():
        try:
            values = dict(parsed())
            if len(values) == len(pairs):
                bench.set_sliders(values)
                return
        except (ValueError, KeyError):
            pass
    for name, value in parsed():
        bench.set_slider(name, value)


def cmd_strain(args) -> int:
    """Strain of one morph (as it always was), of a SET of sliders (--slider), or of
    every pair of them (--pairs)."""
    bench = _bench(args)
    if args.pairs:
        rows = bench.strain_pairs(args.amount, args.threshold, args.top, args.by)
        return _out(args, rows, render=text.strain_pairs)
    if args.slider:
        _sliders(bench, args.slider)
        rows = bench.strain_set(None, args.threshold)
        return _out(args, rows, render=text.strain_set)
    return _out(args, bench.strain(args.amount, args.threshold, args.morph),
                _columns("shape", "morph", "maxStrain", "p99Strain", "overThreshold", "worstBounds",
                         maxStrain="max", p99Strain="p99", overThreshold="edgesOver"))


def cmd_budget(args) -> int:
    """Amplitude budget: at what value each slider crosses the strain threshold."""
    rows = _bench(args).budget(args.threshold)
    return _out(args, rows, render=text.budget)


def cmd_layers(args) -> int:
    return _out(args, _bench(args).layers(args.morph, args.base, args.adjacent),
                _columns("follower", "followerMax", "baseMax", "ratio", "missing", "contact", "adjacent", "expectedMax",
                         missing="notFollowing"),
                t("cli.empty.noAdjacentCovers") if args.adjacent else None)


def cmd_binding(args) -> int:
    bench = _bench(args)
    shape = args.shape or bench.base_shape()
    if args.json:
        return _out(args, {"touched": bench.morph_bones(shape, args.morph),
                           "leftBehind": bench.bones_left_behind(shape, args.morph)})
    print(t("cli.msg.bonesMoved"))
    print(text.table(bench.morph_bones(shape, args.morph),
                     _columns("bone", "share"), t("cli.empty.none")))
    print()
    print(t("cli.msg.bonesPartly"))
    print(text.table(bench.bones_left_behind(shape, args.morph),
                     _columns("bone", "leftBehind"),
                     t("cli.empty.noSuch")))
    return 0


def cmd_focus(args) -> int:
    """Aiming the camera in numbers: where it looks, and what it could take into frame."""
    bench = _bench(args)
    if args.bone or args.morph or args.shape:
        if args.bone:
            state = bench.focus_bone(args.bone)
        elif args.morph:
            state = bench.focus_morph(args.morph)
        else:
            state = bench.focus_shape(args.shape)
        focus = state["focus"]
        return _out(args, focus if args.json else t(
                   "cli.msg.looking", name=focus["name"], radius=focus["radius"],
                   centre=" ".join("%g" % x for x in focus["centre"])))
    targets = bench.focus_targets()
    if args.json:
        return _out(args, targets)
    cols = _columns("name", "centre", "radius", name="target")
    for kind, title in (("shapes", _col("shapeKind")), ("bones", _col("boneKind")),
                        ("morphs", _col("morphKind"))):
        print("%s:" % title)
        print(text.table(targets[kind], cols, t("cli.empty.nothing")))
        print()
    return 0


def _apply_view(bench: MorphBench, args) -> None:
    """View keys into facade calls, in the order in which they depend on one another.
    A command need not have a key at all (`fit` has no view): then it is simply unset."""
    opt = lambda name, default=None: getattr(args, name, default)  # noqa: E731
    _sliders(bench, opt("slider") or [])
    if opt("only"):
        bench.only([s.strip() for s in args.only.split(",") if s.strip()])
    if opt("colour", "shade") != "shade" or opt("morph"):
        bench.colour_by(opt("colour", "shade"), opt("morph"))
    if opt("zoom") is not None:
        bench.zoom(args.zoom)
    if opt("size"):
        w, _, h = args.size.partition("x")
        if not (w.strip().isdigit() and h.strip().isdigit()):
            raise ValueError(t("cli.err.size", value=args.size))
        bench.resize(int(w), int(h))
    if opt("focus_bone"):
        bench.focus_bone(args.focus_bone)
    elif opt("focus_morph"):
        bench.focus_morph(args.focus_morph)
    elif opt("focus_shape"):
        bench.focus_shape(args.focus_shape)
    elif opt("focus_sphere") is not None:
        bench.focus_sphere(*_numbers(args.focus_sphere, "--focus-sphere", 4, 4))
    if opt("view"):
        bench.preset(args.view)
    if opt("look"):
        bench.look(*_numbers(args.look, "--look", 2, 2))
    if opt("pan"):
        bench.pan(*_numbers(args.pan, "--pan", 2, 2))
    if opt("zoom_at"):
        bench.zoom_at(*_numbers(args.zoom_at, "--zoom-at", 3, 3))
    if opt("light"):
        bench.light_follow_camera(args.light == "camera")
    if opt("light_dir"):
        bench.light_direction(*_numbers(args.light_dir, "--light-dir", 3, 3))
    if opt("light_power"):
        bench.light_power(*_numbers(args.light_power, "--light-power", 1, 3))
    if opt("colliders"):
        if not bench.has_skeleton():
            raise ValueError(t("cli.err.collidersNoSkeleton", file=bench.cfg["skeletonFile"]))
        bench.show_colliders(True, bool(opt("bumper")))
        _ragdoll_note(args, bench)


def _assign(bench: MorphBench, args) -> None:
    """`--assign tail=smp,ear=cbpc`: who a chain is given to for this run, over the settings."""
    raw = getattr(args, "assign", None)
    if not raw:
        return
    pairs = {}
    for item in str(raw).split(","):
        needle, sep, engine = item.partition("=")
        if not sep or not needle.strip():
            raise ValueError(t("cli.err.assignPair", value=item))
        pairs[needle.strip()] = engine.strip()
    bench.assign_chains(pairs)


def cmd_chains(args) -> int:
    """Bone chains for swinging physics: vertices along the links, breaks, who owns what."""
    bench = _bench(args)
    _assign(bench, args)
    if getattr(args, "only", None):
        bench.only([s.strip() for s in args.only.split(",") if s.strip()])
    rows = bench.chains(args.engine, bench.visible_shapes() if args.only else None)
    return _out(args, rows, render=text.chains)


def _physics_check(bench: MorphBench, args, layer) -> int:
    """A ready settings file against the skeleton and the mesh: the engine keeps quiet
    about mistakes, we do not. Exit code 3 - there are findings; 0 - the file refers
    only to what exists."""
    path = Path(args.check)
    if not path.is_file():
        raise ValueError(t("cli.err.noCheckFile", path=path))
    content = path.read_text(encoding="utf-8", errors="replace")
    bones = bench.skeleton_bones()
    if args.engine == "smp":
        rows = layer.check(content, bones, bench.model.shape_names() if bench.is_open() else None)
    else:
        rows = layer.check(content, bones)
    if args.json:
        _out(args, {"file": str(path), "engine": args.engine, "problems": rows, "ok": not rows})
    else:
        _out(args, rows, _columns("kind", "name", "where", "problem"),
             t("cli.msg.checkClean", file=path.name,
               andMesh=t("cli.msg.andMesh")
               if args.engine == "smp" and bench.is_open() else ""))
    return 3 if rows else 0


def cmd_physics(args) -> int:
    """Settings of one swinging engine - SMP or CBPC - as text in its own format.

    Chains given to the other engine are not written: SMP and CBPC are different engines,
    and one bone cannot be given to both. The head of the text lists which chain is given
    to whom and which are given to nobody. Capsules along the links (CBPC reads those) are
    counted by the facade; the text is put together by the presenter `morphbench/physics/fsmp/__init__.py`
    or `morphbench/physics/cbpc/__init__.py`.
    """
    from morphbench.physics import cbpc, fsmp as smp
    bench = _bench(args)
    if not bench.has_skeleton():
        raise ValueError(t("cli.err.noSkeleton"))
    if args.check:
        return _physics_check(bench, args, smp if args.engine == "smp" else cbpc)
    _assign(bench, args)
    _apply_view(bench, args)
    layer = smp if args.engine == "smp" else cbpc
    shapes = bench.visible_shapes()                  # skin is what is visible, as with fit
    chains = bench.chains(shapes=shapes)
    rows = bench.chain_capsules(args.engine, args.percentile, shapes=shapes)
    summary = bench.summary()
    title = "%s + %s" % (Path(summary["nif"]).name, Path(summary["skeleton"]).name)
    body = layer.text(rows, chains, bench.cfg, title)
    written = {r["chain"] for r in layer.selected(rows)}
    result = {"engine": args.engine,
              "chains": [{"chain": c["chain"], "engine": c["engine"], "fit": c["fit"],
                          "break": c["break"], "vertices": c["vertices"],
                          "written": c["chain"] in written} for c in chains],
              "text": body}
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(body, encoding="utf-8")
        result["saved"] = str(out.resolve())
    if args.json:
        _out(args, result)
    elif args.out:
        print(t("cli.msg.saved", path=result["saved"]))
    else:
        print(body, end="")
    return 0


def cmd_bounds(args) -> int:
    """Bounding spheres of the shapes: the one in the file, the one the geometry reaches
    out to, the one it needs; --write puts the corrected ones into a new file."""
    bench = _bench(args)
    if not args.write:
        return _out(args, bench.bounds(args.shape, args.margin), render=text.bounds)
    result = bench.bounds_write(args.write, args.shape, args.margin, shrink=args.shrink)
    if args.json:
        return _out(args, result)
    kept = t("cli.msg.boundsKept", count=len(result["kept"])) if result["kept"] else ""
    return _out(args, text.bounds(result["rows"]) + "\n" + t(
        "cli.msg.boundsWritten", path=result["saved"], count=len(result["shapes"]), kept=kept))


def cmd_colliders(args) -> int:
    """Capsules of the skeleton in numbers: where they stand, what they are, how they
    sit against the skin."""
    bench = _bench(args)
    if not bench.has_skeleton():
        raise ValueError(t("cli.err.noSkeleton"))
    _ragdoll_note(args, bench)
    rows = bench.colliders(args.find)
    if args.clearance:
        if not bench.is_open():
            raise ValueError(t("cli.err.clearanceNeedsMesh"))
        fit = {r["bone"]: r for r in bench.collider_clearance(args.find)}
        for row in rows:
            row["clearance"] = fit.get(row["bone"])
    return _out(args, rows, render=text.colliders)


def cmd_fit(args) -> int:
    """Fit the capsules to the skin at the current sliders."""
    bench = _bench(args)
    if not bench.has_skeleton():
        raise ValueError(t("cli.err.noSkeleton"))
    _apply_view(bench, args)
    _ragdoll_note(args, bench)
    rows = bench.collider_fit(args.find, args.percentile, bundle=args.bundle or 1,
                              split=args.split)
    result = {"fitted": rows, "ragdoll": bench.ragdoll()}
    if args.ppb:
        result["ppb"] = ppb.lines(bench.collider_local(args.find))
    if args.save:
        result["saved"] = bench.collider_save(args.save)
    if args.json:
        return _out(args, result)
    lines = [text.fitted(rows)]
    if args.save:
        lines.append(t("cli.msg.skeletonSaved", path=result["saved"]))
    if args.ppb:
        lines.append("\n".join(result["ppb"]))
    return _out(args, "\n".join(lines))


def cmd_render(args) -> int:
    from morphbench.gui.raster import Raster
    bench = _bench(args)
    _apply_view(bench, args)
    path = Raster(bench).save(args.out)
    return _out(args, {"saved": str(path), "view": bench.view_state(),
                       "sliders": bench.sliders()} if args.json else t("cli.msg.frame", path=path))


def cmd_sheet(args) -> int:
    from morphbench.gui.raster import Raster
    bench = _bench(args)
    _apply_view(bench, args)
    views = [v.strip() for v in args.views.split(",")] if args.views else None
    saved = Raster(bench).contact_sheet(args.out, views, args.prefix)
    return _out(args, {"saved": [str(p) for p in saved]} if args.json
                else "\n".join(str(p) for p in saved))


def _page_mode(bench, args):
    bench.workspace_mode(args.mode)
    if args.slots_project:
        from morphbench.slots import body_slots
        body_slots.load_into(bench, body_slots.read_project(args.slots_project))


def cmd_web(args) -> int:
    from morphbench.gui.web import WebPage
    bench = _bench(args)
    _apply_view(bench, args)
    _page_mode(bench, args)
    path = WebPage(bench).save(args.out)
    return _out(args, {"saved": str(path), "view": bench.view_state(),
                       "sliders": bench.sliders()} if args.json else t("cli.msg.page", path=path))


def _json_document(value) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def cmd_slots(args) -> int:
    """Offline placement authoring; replay exactly the facade calls offered on the page."""
    from morphbench.slots import body_slots
    if ((args.editor and (args.out or args.package)) or
            (not args.editor and (args.session_out or args.preset_out))):
        raise ValueError(t("slots.outputs"))
    outputs = [value for value in (args.out, args.package, args.session_out, args.preset_out) if value]
    if len({os.path.normcase(os.path.abspath(value)) for value in outputs}) != len(outputs):
        raise ValueError(t("slots.outputs"))
    bench = _bench(args, optional=True)
    bench.slots_mode("slots")
    if args.project:
        body_slots.load_into(bench, body_slots.read_project(args.project))
    else:
        bench.slots_metadata({"namespace": args.provider, "reference": {
            "rig": body_slots.RIG, "units": body_slots.UNITS, "axes": body_slots.AXES}})
    actions = body_slots.read_project(args.recipe) if args.recipe else []
    if type(actions) is not list:
        raise ValueError(t("slots.invalid", field="recipe"))
    try:
        actions = actions + [json.loads(value) for value in args.action]
    except json.JSONDecodeError:
        raise ValueError(t("slots.invalid", field="action JSON")) from None
    bench.slots_replay(actions)
    schema = None if args.editor else body_slots.to_schema(bench)
    inputs = (args.project, args.recipe, args.nif, args.tri, args.skeleton, args.hkx)
    # Prepare every requested document before writing the first output file.
    documents = []
    if args.out:
        documents.append((args.out, _json_document(schema)))
    if args.package:
        documents.append((args.package, body_slots.package(bench)))
    if args.session_out:
        documents.append((args.session_out, _json_document(bench.slots_recipe())))
    if args.preset_out:
        name = bench.slots_state()["selectedVariant"]
        if name is None:
            raise ValueError(t("slots.presetSelection"))
        preset = body_slots.placement_preset(bench.slots_variant_preset(name))
        documents.append((args.preset_out, _json_document(preset)))
    saved = [body_slots.write_new(path, data, inputs) for path, data in documents]
    result = bench.slots_state() if args.editor else {
        "project": schema, "effective": bench.slots_effective(), "preview": bench.slots_preview(), "session": bench.slots_session()}
    result["saved"] = saved
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def cmd_env(args) -> int:
    """Where we run: under MO2 or not, which games are visible, what the browse root
    falls back to."""
    env = MorphBench().environment()
    if args.json:
        return _out(args, env)
    print(t("cli.env.insideMo2", yes=_yesno(env["insideMo2"])))
    print(t("cli.env.root", root=env["dataRoot"] or t("cli.env.rootUnset")))
    print(t("cli.env.games", games=", ".join("%s (%s)" % (g["game"], g["root"])
                                             for g in env["games"]) or t("cli.empty.nothing")))
    return 0


def cmd_workspace(args) -> int:
    """Replay the same bounded document/capsule actions as the workspace UI."""
    from morphbench.slots import body_slots
    from morphbench.physics.document import parse_document
    if (not args.parity_out and any(value is not None for value in
                                  (args.runtime_evidence, args.runtime_stage, args.runtime_animation))
            or args.slider and not (args.session_out or args.parity_out)):
        raise ValueError(t("physicsw.evidenceOutput"))
    bench = _bench(args, optional=True)
    actions = []
    for source, kind, method in ((args.physics_config, args.kind, "physics_replace"),
                                 (args.ppb_config, "ppb", "ppb_replace")):
        if not source:
            continue
        path = Path(source)
        raw = path.read_bytes()
        limit = int(bench.cfg["physicsMaxChars"])
        if len(raw) > limit * 4:
            raise ValueError(t("workspace.large"))
        document = parse_document(kind, raw.decode("utf-8"), max_chars=limit,
                                  max_fields=int(bench.cfg["physicsMaxFields"]),
                                  source_name=path.name if kind != "ppb" else None)
        actions.append({"method": method, "args": [document]})
    if args.recipe:
        recipe = body_slots.read_project(args.recipe)
        actions += bench.workspace_actions(recipe)
    actions += [json.loads(value) for value in args.action]
    if args.mode:
        actions.append({"method": "workspace_mode", "args": [args.mode]})
    if args.respect_file_visibility or args.show_file_hidden:
        actions.append({"method": "respect_file_visibility", "args": [True, args.show_file_hidden]})
    bench.workspace_replay(actions)
    _sliders(bench, args.slider)
    # Preserve the final weight (including zero) and ordered slider values in a saved preview.
    physics = bench.physics_state()
    documents = []
    if args.session_out:
        replaced = {"physics_weight"}
        if args.slider:
            replaced.add("morph_restore")
        saved_actions = [row for row in actions if row["method"] not in replaced]
        saved_actions.append({"method": "physics_weight", "args": [physics["previewWeight"]]})
        if args.slider:
            source = bench.morph_source()
            if source is None:
                raise ValueError(t("workspace.morphSource"))
            saved_actions.append({"method": "morph_restore", "args": [source, list(bench.sliders().items())]})
        if len(saved_actions) > int(bench.cfg["workspaceActionLimit"]):
            raise ValueError(t("workspace.invalid", field="actions"))
        recipe = {"format": "morphbench-workspace", "version": 1,
                  "source": bench.workspace_source(), "actions": saved_actions}
    if args.config_out:
        if physics["document"] is None:
            raise ValueError(t("workspace.invalid", field="document"))
        documents.append((args.config_out, bench.physics_export().encode("utf-8")))
    if args.ppb_out:
        documents.append((args.ppb_out, bench.ppb_export().encode("utf-8")))
    if args.session_out:
        documents.append((args.session_out, _json_document(recipe)))
    outputs = [value for value in (args.config_out, args.ppb_out, args.skeleton_out, args.session_out, args.parity_out) if value]
    inputs = [value for value in (args.nif, args.tri, args.skeleton, args.hkx, args.recipe,
                                  args.physics_config, args.ppb_config, args.runtime_evidence) if value]
    canonical = lambda value: os.path.normcase(os.path.abspath(os.path.normpath(value)))
    if len({canonical(value) for value in outputs}) != len(outputs):
        raise ValueError(t("workspace.invalid", field="outputs"))
    for output in outputs:
        if Path(output).exists() or any(canonical(output) == canonical(value) for value in inputs):
            raise ValueError(t("slots.exists", path=output))
    if args.parity_out:
        evidence = bench.physics_evidence(runtime_evidence=args.runtime_evidence, runtime_stage=args.runtime_stage,
                                          runtime_animation=args.runtime_animation)
        data = (json.dumps(evidence, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n").encode("utf-8")
        documents.append((args.parity_out, data))
    saved = []
    if args.skeleton_out:
        saved.append(bench.collider_save(args.skeleton_out))
    saved += [body_slots.write_new(path, data, inputs) for path, data in documents]
    result = {"workspace": bench.workspace_state(), "colliders": bench.collider_editor_payload(), "sliders": bench.sliders(),
              "physics": physics, "ppb": bench.ppb_state(), "envelopes": bench.physics_envelopes(), "saved": saved}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def cmd_addons(args) -> int:
    bench = MorphBench()
    if sum(bool(getattr(args, name, None))
           for name in ("install", "load", "update", "enable", "disable")) > 1:
        raise ValueError(t("err.addonParams"))
    if args.install:
        bench.addon_install(args.install)
    if getattr(args, "load", None):
        bench.addon_load(args.load)
    if getattr(args, "update", None):
        bench.addon_update(args.update)
    if args.enable or args.disable:
        bench.addon_enable(args.enable or args.disable, bool(args.enable))
    return _out(args, bench.addons())


def cmd_catalog(args) -> int:
    """A catalogue of meshes under a root: number, path from the root, morph format."""
    bench = MorphBench()
    rows = bench.catalog(args.root, with_morphs=not args.all)
    if args.find:
        low = args.find.lower()
        rows = [r for r in rows if low in r["name"].lower()]
    return _out(args, rows, _columns("index", "name", "kind", name="mesh", kind="morphKind"),
                t("cli.empty.noMeshesWithMorphs") if not args.all else t("cli.empty.noMeshes"))


def cmd_serve(args) -> int:
    """A page with the list of meshes on a local port: pick a body without restarting.

    With no keys it simply brings a server up. If one is already up at that address,
    a second is not started: it is handed the browse root and the page is opened. Under
    MO2 that is exactly how the path travels - the game Data this process sees through
    usvfs.
    """
    from morphbench.gui.serve import ServerLink, WebServer
    bench = MorphBench()
    cfg = bench.cfg
    _page_mode(bench, args)
    link = ServerLink(args.host or cfg["serveHost"],
                      cfg["servePort"] if args.port is None else args.port)
    if args.status:
        return _serve_status(bench, link, args)
    if args.stop:
        return _serve_stop(link, args)
    state = link.probe()
    if state == "busy":
        raise ValueError(t("serve.portTaken", port=link.port))
    if state == "slow":
        raise ValueError(t("serve.portSilent", url=link.url, seconds=link.timeout))
    if state == "ours":
        return _hand_over(bench, link, args)
    try:
        server = WebServer(bench, root=args.root, host=args.host, port=args.port,
                           with_morphs=not args.all)
    except OSError as e:
        # The port was taken between the probe and the start: refuse in words, the same
        # way as for another program.
        if getattr(e, "winerror", None) == 10048 or e.errno == errno.EADDRINUSE:
            raise ValueError(t("serve.portTaken", port=link.port)) from None
        raise
    if args.nif:
        bench.open(args.nif, args.tri, getattr(args, "skeleton", None))
    elif args.skeleton:
        bench.open_skeleton(args.skeleton)
    if getattr(args, "parent", None):
        # Leave together with whoever started it: otherwise a window killed outright
        # leaves an invisible server sitting on a live MO2 overlay, and the next run
        # silently attaches to that one.
        server.watch_parent(args.parent)
    _out(args, {"started": True, "url": server.url,
                "root": None if server.root is None else str(server.root),
                "insideMo2": bench.environment()["insideMo2"]} if args.json else
         t("cli.serve.browsing", root=server.root or t("cli.serve.rootOnPage"))
         + "\n" + t("cli.serve.pageAt", url=server.url))
    sys.stdout.flush()                      # the address shows at once, even into a pipe
    server.run(open_browser=not args.no_browser)
    return 0


#: The server state as a localisation key rather than as text: two places print it.
_STATES = {"free": "cli.state.free", "ours": "cli.state.ours",
           "busy": "cli.state.busy", "slow": "cli.state.slow"}


def _serve_status(bench: MorphBench, link, args) -> int:
    """Whether a server is alive at the address from the settings - and what this process
    knows about its own surroundings."""
    status = link.status()
    here = bench.environment()
    status["hereInsideMo2"] = here["insideMo2"]
    status["hereDataRoot"] = here["dataRoot"]
    status["hereCandidates"] = here["candidates"]     # what this process sees in game Data
    if args.json:
        return _out(args, status)
    lines = [t("cli.status.server", state=t(_STATES[status["state"]]), url=status["url"])]
    if status["state"] == "ours":
        lines.append(t("cli.status.serverEnv", yes=_yesno(status["insideMo2"]),
                       root=status["root"] or t("cli.status.rootUnset"),
                       meshes="" if status["meshes"] is None
                       else t("cli.status.meshes", count=status["meshes"])))
    lines.append(t("cli.status.here", yes=_yesno(here["insideMo2"]),
                   data=here["dataRoot"] or t("cli.no")))
    return _out(args, "\n".join(lines))


def _serve_stop(link, args) -> int:
    state = link.probe()
    if state != "ours":
        raise ValueError(t("cli.err.nothingToStop", url=link.url, state=t(_STATES[state])))
    got = link.shutdown()
    return _out(args, got if args.json else t("cli.msg.stopped", url=got["url"]))


def _hand_over(bench: MorphBench, link, args) -> int:
    """A server is already up: hand it the root and open the page, rather than start
    a second one."""
    here = bench.environment()
    there = link.environment()
    if here["insideMo2"] and not there["insideMo2"]:
        raise ValueError(t("serve.foreignServer", url=link.url))
    root = args.root if args.root is not None else here["dataRoot"]
    handed = link.set_root(root) if root is not None else None
    if args.nif or args.skeleton or args.slots_project:
        raise ValueError(t("serve.openMeshOnPage", url=link.url))
    if not args.no_browser:
        link.open_page(mode=args.mode)
    return _out(args, {"started": False, "url": link.url, "root": there.get("root") if handed is None
                       else handed["root"], "handed": handed, "insideMo2": there["insideMo2"]}
                if args.json else
                t("serve.alreadyUp", url=link.url) + ("" if handed is None else "\n" + t(
                    "serve.handedRoot", root=handed["root"], meshes=handed["meshes"])))


#: What a command does about a mesh. `MESH_NONE` is not "optional with no default": those
#: commands take no mesh path, no `--tri` and no `--skeleton` at all.
MESH_REQUIRED = "required"
MESH_OPTIONAL = "optional"      # `--entry`, or a skeleton alone, can stand instead of a path
MESH_NONE = "none"


class Arg:
    """One argparse declaration. Help lookup is deferred until parser construction."""

    __slots__ = ("flags", "help_key", "options")

    def __init__(self, *flags, help_key: str | None = None, **options):
        self.flags = flags
        self.help_key = help_key
        self.options = options

    def add_to(self, parser) -> None:
        options = dict(self.options)
        if self.help_key:
            options["help"] = t(self.help_key)
        parser.add_argument(*self.flags, **options)


def _options(section, *names):
    """Simple string options whose help key follows the flag, e.g. --session-out."""
    return tuple(Arg("--" + name, help_key=f"cli.opt.{section}.{name.replace('-', '')}") for name in names)


class Command:
    """A named CLI operation with a shared mesh preamble and ordered arguments."""

    __slots__ = ("name", "help_key", "handler", "mesh", "args")

    def __init__(self, name: str, help_key: str, handler, mesh: str = MESH_REQUIRED, args=()):
        self.name = name
        self.help_key = help_key
        self.handler = handler
        self.mesh = mesh
        self.args = tuple(args)

    def add_to(self, sub) -> None:
        parser = sub.add_parser(self.name, help=t(self.help_key))
        if self.mesh != MESH_NONE:
            parser.add_argument("nif", nargs=None if self.mesh == MESH_REQUIRED else "?")
            parser.add_argument("--tri")
            parser.add_argument("--skeleton", help=t("cli.opt.top.skeleton"))
            parser.add_argument("--hkx", help=t("cli.opt.top.hkx"))
            parser.add_argument("--respect-file-visibility", action="store_true", help=t("cli.opt.top.fileVisibility"))
            parser.add_argument("--show-file-hidden", action="store_true", help=t("cli.opt.top.fileHidden"))
            self._json(parser)
        arguments = parser.add_mutually_exclusive_group() if self.name == "addons" else parser
        for arg in self.args:
            arg.add_to(arguments)
        if self.mesh == MESH_NONE:
            # Keep --json last in help for commands without a mesh preamble.
            self._json(parser)
        parser.set_defaults(func=self.handler)

    @staticmethod
    def _json(parser) -> None:
        # No default: otherwise --json put BEFORE the name of the command would be wiped.
        parser.add_argument("--json", action="store_true", default=argparse.SUPPRESS)


#: The view keys, shared by the three commands that produce a picture. `_apply_view` reads
#: exactly these, and a command that has none of them simply leaves them unset.
VIEW_ARGS = (
    *_options("view", "entry", "root"),
    Arg("--out", required=True),
    Arg("--view"),
    Arg("--colour", "--color", default="shade",
        choices=["shade", "bone", "morph", "strain"]),
    Arg("--morph"),
    Arg("--slider", action="append", default=[]),
    Arg("--only"),
    Arg("--zoom", type=float),
    *_options("view", "look", "pan"),
    Arg("--size"),
    Arg("--zoom-at", help_key="cli.opt.view.zoomat"),
    Arg("--light", choices=["camera", "world"], help_key="cli.opt.view.light"),
    *_options("view", "light-dir", "light-power"),
    Arg("--focus-bone"), Arg("--focus-morph"), Arg("--focus-shape"),
    Arg("--focus-sphere", help_key="cli.opt.view.focusSphere"),
    Arg("--colliders", action="store_true", help_key="cli.opt.view.colliders"),
    Arg("--bumper", action="store_true", help_key="cli.opt.view.bumper"),
)

PAGE_ARGS = (
    Arg("--mode", choices=("mesh", "morphs", "colliders", "physics", "slots"),
        default="mesh", help_key="cli.opt.workspace.mode"),
    Arg("--slots-project", help_key="cli.opt.slots.project"),
)


def _command(name, handler, mesh=MESH_REQUIRED, args=()):
    return Command(name, "cli.cmd." + name, handler, mesh, args)


# Command order is part of --help.
COMMANDS = (
    _command("addons", cmd_addons, mesh=MESH_NONE,
            args=_options("addons", "install", "load", "update", "enable", "disable")),
    _command("summary", cmd_summary),
    _command("visibility", cmd_visibility),
    _command("shapes", cmd_shapes),
    _command("bones", cmd_bones, args=(Arg("--shape"), Arg("--find"))),
    _command("morphs", cmd_morphs, args=(Arg("--morph"), Arg("--shape"))),
    _command("fields", cmd_fields, mesh=MESH_OPTIONAL, args=(
        Arg("--body-slide", action="append", default=[], help_key="cli.opt.fields.bodyslide"),
        *_options("fields", "osp", "project", "preset", "package", "title", "check-build", "build-zip"),
        Arg("--presets", action="store_true", help_key="cli.opt.fields.presets"),
        Arg("--field-precision", choices=("source", "bodyslide", "trip"), help_key="cli.opt.fields.fieldprecision"),
        Arg("--weight", type=int, choices=(0, 100), help_key="cli.opt.fields.weight"),
        Arg("--shape"), Arg("--morph"), *_options("fields", "reference", "combine", "recipe", "recipe-out", "section"),
        Arg("--amount", type=float, help_key="cli.opt.fields.amount"),
        Arg("--sparse", action="store_true", help_key="cli.opt.fields.sparse"),
        Arg("--action", action="append", default=[], help_key="cli.opt.fields.action"),
    )),
    _command("empty", cmd_empty),
    _command("missing", cmd_missing, args=(Arg("names", nargs="+"),)),
    _command("strain", cmd_strain, args=(
        Arg("--morph"),
        Arg("--amount", type=float, default=1.0),
        Arg("--threshold", type=float, help_key="cli.opt.strain.threshold"),
        Arg("--slider", action="append", default=[], help_key="cli.opt.strain.slider"),
        Arg("--pairs", action="store_true", help_key="cli.opt.strain.pairs"),
        Arg("--top", type=int, default=10, help_key="cli.opt.strain.top"),
        Arg("--by", choices=["max", "gain"], default="max", help_key="cli.opt.strain.by"),
    )),
    _command("budget", cmd_budget, args=(
        Arg("--threshold", type=float, help_key="cli.opt.budget.threshold"),
    )),
    _command("layers", cmd_layers, args=(
        Arg("--morph", required=True),
        Arg("--base", help_key="cli.opt.layers.base"),
        Arg("--adjacent", action="store_true", help_key="cli.opt.layers.adjacent"),
    )),
    _command("binding", cmd_binding, args=(
        Arg("--shape", help_key="cli.opt.binding.shape"),
        Arg("--morph", required=True),
    )),
    _command("chains", cmd_chains, args=(
        Arg("--engine", choices=("smp", "cbpc"),
            help_key="cli.opt.chains.engine"),
        *_options("chains", "only", "assign"),
    )),
    _command("physics", cmd_physics, args=(
        Arg("--engine", choices=("smp", "cbpc"), required=True,
            help_key="cli.opt.physics.engine"),
        *_options("physics", "assign", "out", "check"),
        Arg("--percentile", type=float, help_key="cli.opt.physics.percentile"),
        Arg("--slider", action="append", default=[]),
        Arg("--only", help_key="cli.opt.physics.only"),
    )),
    _command("bounds", cmd_bounds, args=(
        Arg("--shape", help_key="cli.opt.bounds.shape"),
        Arg("--margin", type=float, help_key="cli.opt.bounds.margin"),
        # `--out` is the spelling every other writing command uses; `--write` is kept
        # because links and scripts written before it was unified still say so.
        Arg("--out", "--write", dest="write", help_key="cli.opt.bounds.write"),
        Arg("--shrink", action="store_true", help_key="cli.opt.bounds.shrink"),
    )),
    _command("colliders", cmd_colliders, mesh=MESH_OPTIONAL, args=(
        Arg("--find", help_key="cli.opt.colliders.find"),
        Arg("--clearance", action="store_true", help_key="cli.opt.colliders.clearance"),
    )),
    _command("focus", cmd_focus, args=(
        Arg("--bone", help_key="cli.opt.focus.bone"),
        Arg("--morph"),
        Arg("--shape"),
    )),
    _command("fit", cmd_fit, mesh=MESH_OPTIONAL, args=(
        Arg("--entry"),
        Arg("--root"),
        Arg("--find", help_key="cli.opt.fit.find"),
        Arg("--percentile", type=float, help_key="cli.opt.fit.percentile"),
        Arg("--bundle", type=int, help_key="cli.opt.fit.bundle"),
        Arg("--split", choices=("axis", "kmeans"),
            help_key="cli.opt.fit.split"),
        # As with `bounds`: `--out` everywhere, `--save` still accepted.
        Arg("--out", "--save", dest="save", help_key="cli.opt.fit.save"),
        Arg("--ppb", action="store_true", help_key="cli.opt.fit.ppb"),
        Arg("--slider", action="append", default=[]),
        Arg("--only"),
    )),
    _command("render", cmd_render, mesh=MESH_OPTIONAL, args=VIEW_ARGS),
    _command("sheet", cmd_sheet, mesh=MESH_OPTIONAL, args=VIEW_ARGS + (
        Arg("--views"),
        Arg("--prefix", default="view"),
    )),
    _command("web", cmd_web, mesh=MESH_OPTIONAL, args=VIEW_ARGS + PAGE_ARGS),
    _command("workspace", cmd_workspace, mesh=MESH_OPTIONAL, args=(
        Arg("--physics-config", help_key="cli.opt.workspace.config"),
        Arg("--ppb-config", help_key="cli.opt.workspace.ppbconfig"),
        Arg("--ppb-out", help_key="cli.opt.workspace.ppbout"),
        Arg("--kind", choices=("fsmp", "cbpc"), default="fsmp", help_key="cli.opt.workspace.kind"),
        Arg("--recipe", help_key="cli.opt.workspace.recipe"),
        Arg("--action", action="append", default=[], help_key="cli.opt.workspace.action"),
        Arg("--mode", choices=("morphs", "colliders", "physics", "slots"), help_key="cli.opt.workspace.mode"),
        *_options("workspace", "config-out", "skeleton-out", "session-out", "parity-out"),
        Arg("--slider", action="append", default=[], help_key="cli.opt.workspace.slider"),
        *_options("workspace", "runtime-evidence", "runtime-stage", "runtime-animation"),
    )),
    _command("slots", cmd_slots, mesh=MESH_OPTIONAL, args=(
        Arg("--project", help_key="cli.opt.slots.project"),
        Arg("--provider", default="morphbench", help_key="cli.opt.slots.provider"),
        Arg("--action", action="append", default=[], help_key="cli.opt.slots.action"),
        Arg("--recipe", help_key="cli.opt.slots.recipe"),
        Arg("--editor", action="store_true", help_key="cli.opt.slots.editor"),
        *_options("slots", "session-out", "preset-out", "out", "package"),
    )),
    # Commands that need no mesh: the surroundings, the catalogue, the page with the list.
    _command("env", cmd_env, mesh=MESH_NONE),
    _command("catalog", cmd_catalog, mesh=MESH_NONE, args=(
        Arg("root", nargs="?", help_key="cli.opt.catalog.root"),
        Arg("--all", action="store_true", help_key="cli.opt.catalog.all"),
        Arg("--find", help_key="cli.opt.catalog.find"),
    )),
    _command("serve", cmd_serve, mesh=MESH_NONE, args=PAGE_ARGS + (
        Arg("--skeleton", help_key="cli.opt.top.skeleton"),
        Arg("--root", help_key="cli.opt.serve.root"),
        Arg("--nif", help_key="cli.opt.serve.nif"),
        Arg("--tri"),
        Arg("--host", help_key="cli.opt.serve.host"),
        Arg("--port", type=int, help_key="cli.opt.serve.port"),
        Arg("--all", action="store_true", help_key="cli.opt.serve.all"),
        Arg("--no-browser", action="store_true",
            help_key="cli.opt.serve.nobrowser"),
        Arg("--parent", type=int, help_key="cli.opt.serve.parent"),
        Arg("--status", action="store_true", help_key="cli.opt.serve.status"),
        Arg("--stop", action="store_true", help_key="cli.opt.serve.stop"),
    )),
)


# Retain the working adapters, translations and tests for both unreleased commands.
WITHHELD = ("chains", "physics")


def offered():
    """The commands the command line actually exposes: the table minus what is withheld."""
    return tuple(c for c in COMMANDS if c.name not in WITHHELD)


def catalogue_keys() -> list[str]:
    """Include every command and option key, even for withheld commands."""
    keys = []
    for command in COMMANDS:
        keys.append(command.help_key)
        keys += [arg.help_key for arg in command.args if arg.help_key]
    return keys


def _report_settings(cfg: Config) -> None:
    """Whatever the settings collected while being read, said once before anything else.

    Through a journal, because that is the module that decides how a record looks - but
    with a stream sink only: a command that answers in a second has no business opening a
    log file of its own, and the file a broken `morphbench.json` names may be the very
    thing that cannot be written.
    """
    if not cfg.notes:
        return
    journal = Journal([StreamSink(sys.stderr, "error")], "mb")
    for note in cfg.notes:
        journal.error(note)


def main(argv=None) -> int:
    # Language is settled BEFORE the parser is built: argparse help is text too,
    # and it is put together at parser construction, not at printing.
    cfg = Config()
    _report_settings(cfg)
    ap = argparse.ArgumentParser(prog="mb", description=t("cli.usage"),
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--json", action="store_true", help=t("cli.opt.top.json"))
    sub = ap.add_subparsers(dest="cmd", required=True)
    for command in offered():
        command.add_to(sub)

    args = ap.parse_args(argv)
    try:
        return args.func(args)
    except _REFUSALS as e:
        # A refusal of the facade is not a crash of the program: one line and code 2,
        # the same as argparse gives.
        message = e.args[0] if e.args and isinstance(e.args[0], str) else str(e)
        print("%s: %s" % (args.cmd, message), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
