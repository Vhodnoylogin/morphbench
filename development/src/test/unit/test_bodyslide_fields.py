"""OSD and OSP controls. All input bytes are generated in a private temporary tree."""
from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import numpy as np

import common
from morphbench.morphs import bodyslide as bs, osd
from morphbench.morphs import bodyslide_build as batch, outfit_project as studio

SOURCE = r"""<SliderSetInfo version="1">
<SliderSet name="NeverNude">
 <DataFolder>Body</DataFolder><SourceFile>Shape.nif</SourceFile>
 <OutputPath>meshes\actors\character assets</OutputPath><OutputFile>Test</OutputFile>
 <Shape target="Skin" DataFolder="Base">Body</Shape>
 <Shape target="Bra">Cloth</Shape>
 <Slider name="Width" small="0" big="0">
  <Data name="SkinWidth" target="Skin">Base.osd\SkinWidth</Data>
  <Data name="BraWidth" target="Bra" local="true">Original.osd\BraWidth</Data>
 </Slider>
 <Slider name="UV" uv="true"><Data name="UV" target="Skin">Base.osd\UV</Data></Slider>
 <Slider name="Crop" zap="true" hidden="true" small="100" big="100">
  <Data name="Zap" target="Skin">Base.osd\Zap</Data>
 </Slider>
</SliderSet>
</SliderSetInfo>"""


def studio_result(project, stem, data):
    """Saved fixture for Width on two targets or a Near/Far clothing split."""
    rows = osd.records(data)
    output = ET.fromstring(SOURCE)
    item = output.find("SliderSet")
    item.find("DataFolder").text = stem
    item.find("Shape[@target='Bra']").set("DataFolder", "Body")
    for link in item.findall("Slider/Data[@local='true']"):
        link.attrib.pop("local")
    for key in ("SkinWidth", "BraWidth"):
        if key.encode() in rows:
            link = item.find(f"Slider/Data[@name='{key}']")
            link.text = f"{stem}.osd\\{key}"
            link.set("local", "true")
    if b"BraNear" in rows:
        for key in ("Near", "Far"):
            slider = ET.SubElement(item, "Slider", name=key, invert="false", small="0", big="0")
            ET.SubElement(slider, "Data", target="Bra", name="Bra" + key, local="true").text = f"{stem}.osd\\Bra{key}"
    return output, rows


class TestBodySlide(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.lib = self.root/"layer"
        self.second = self.root/"lower"
        self.nif = self.lib/"ShapeData/Body/Shape.nif"
        self.osp = self.lib/"SliderSets/Body.osp"
        self.osd = self.second/"ShapeData/Base/Base.osd"
        for path in (self.nif, self.osp, self.osd):
            path.parent.mkdir(parents=True)
        self.osp.write_text(SOURCE, encoding="utf-8")
        self.nif.write_bytes(b"NIF test")
        self.mesh = common.model(common.grid("Body", 3, 3), common.grid("Cloth", 3, 3))
        self.mesh.path = self.nif
        self.mesh.source_sha256 = sha256(self.nif.read_bytes()).hexdigest()
        mock = patch.object(bs.BodyModel, "from_nif", return_value=self.mesh)
        self.addCleanup(mock.stop)
        mock.start()
        field = np.zeros((9, 3))
        field[4, 1] = 2
        self.osd.write_bytes(osd.encode(dict(SkinWidth=field, UV=field, Zap=field)))
        field[4, 1] = 1
        self.nif.with_name("Original.osd").write_bytes(osd.encode(dict(BraWidth=field)))

    def project(self):
        return bs.Library([self.lib, self.second]).open("Body.osp", "NeverNude")

    def preset(self, sliders, *, root=None):
        path = (root or self.lib) / "SliderPresets/Control.xml"
        path.parent.mkdir(exist_ok=True)
        path.write_text('<SliderPresets><Preset name="Test" set="Family">' + sliders
                        + '</Preset></SliderPresets>', encoding="utf-8")
        return path

    def test_preset_two_weights_share_big_zap_and_keep_original_recipe(self):
        path = self.preset('<SetSlider name="Width" size="small" value="-25"/>'
                           '<SetSlider name="Width" size="big" value="45"/>'
                           '<SetSlider name="Crop" size="big" value="0"/>'
                           '<SetSlider name="Added" size="both" value="50"/>', root=self.second)
        lib = bs.Library([self.lib, self.second])
        item, = lib.presets()
        self.assertEqual(item["sha256"], sha256(path.read_bytes()).hexdigest())
        project = lib.open("Body.osp", "NeverNude")
        chosen = project.with_preset(item["file"], item["name"], sha256=item["sha256"])
        self.assertEqual(chosen.preset["sha256"], item["sha256"])
        self.assertIsNone(project.preset)
        self.assertEqual(len(project.visible_rows("Body", 0)), 8)
        for weight, delta in ((0, -.5), (100, .9)):
            self.assertEqual(len(chosen.visible_rows("Body", weight)), 9)
            diff = chosen.default_points("Body", weight) - self.mesh.shapes["Body"].verts
            self.assertAlmostEqual(diff[4, 1], delta, places=5)
        project.editor.apply(dict(op="gain", shape="Body", morph="Width", target="Added", amount=1))
        self.assertEqual(project.editor.recipe(), chosen.editor.recipe())
        diff = chosen.default_points("Body", 0) - self.mesh.shapes["Body"].verts
        self.assertAlmostEqual(diff[4, 1], 1.5, places=5)
        chosen.check_sources()
        self.preset("")
        self.assertEqual(len(lib.presets()), 1)
        with self.assertRaises(ValueError):
            chosen.check_sources()
        with self.assertRaises(ValueError):
            project.with_preset(item["file"], item["name"], sha256=item["sha256"])
        project.check_sources()

    def test_batch_toggles_precede_inversion_and_linked_zaps_only_change_defaults(self):
        self.osp.write_text(SOURCE.replace('name="Width"', 'name="Width" invert="true"')
                            .replace('name="Crop"', 'name="Crop" zaptoggles="Second;"')
                            .replace('</SliderSet>', '<Slider name="Second" zap="true"/>'
                                     '<Slider name="Hold" toggle="true" small="0" big="100">'
                                     '<Sets slider="Width" value="60"/></Slider></SliderSet>'), encoding="utf-8")
        project = self.project()
        self.preset('<SetSlider name="Crop" size="both" value="0"/>'
                    '<SetSlider name="Width" size="both" value="30"/>'
                    '<SetSlider name="Second" size="small" value="0"/>')
        chosen = project.with_preset("Control.xml", "Test")
        np.testing.assert_allclose(chosen.defaults["Width"], [.7, .4])
        self.assertEqual(chosen.defaults["Second"], (0., 1.))

    def test_presets_reject_ambiguous_invalid_and_escaping_selectors(self):
        project = self.project()
        entry = '<SetSlider name="Width" size="both" value="25"/>'
        for invalid in [entry * 2, entry.replace("25", "NaN"), entry.replace("both", "low")]:
            self.preset(invalid)
            with self.assertRaises(ValueError):
                project.with_preset("Control.xml", "Test")
        self.preset(entry)
        for file, title in (("../Control.xml", "Test"), ("Control.xml", "Tes")):
            with self.assertRaises(ValueError):
                project.with_preset(file, title)

    @patch.object(studio, "_run", studio_result)
    def test_cli_replay_split_and_output_preflight(self):
        import mb
        cfg = common.config(self.root)
        base = ["fields", "--json", "--body-slide", str(self.lib), "--body-slide", str(self.second)]

        def call(*args, fail=False):
            output, error = StringIO(), StringIO()
            with (patch.object(mb, "MorphBench", lambda: common.MorphBench(cfg)),
                  patch.object(mb, "Config", return_value=cfg),
                  redirect_stdout(output), redirect_stderr(error)):
                status = mb.main(base + list(args))
            self.assertEqual(status, 2 if fail else 0, error.getvalue())
            if fail:
                self.assertFalse(output.getvalue())
                self.assertIn("fields:", error.getvalue())
            else:
                return json.loads(output.getvalue())

        self.assertEqual(call(), [{"project": "NeverNude", "osp": "Body.osp"}])
        self.preset('<SetSlider name="Width" size="both" value="25"/>')
        self.assertEqual(call("--presets")[0]["file"], "Control.xml")
        call("--project", "NeverNude", fail=True)
        call("--recipe-out", "unused", fail=True)
        base.extend(["--osp", "Body.osp", "--project", "NeverNude"])
        self.assertEqual(call("--preset", "Control.xml?Test")["preset"]["name"], "Test")
        call("--presets", fail=True)
        call("--preset", "Test", fail=True)
        call("--field-precision", "trip", fail=True)
        self.assertEqual(call("--field-precision", "trip", "--shape", "Cloth", "--morph", "Width")
                         ["fieldPrecision"], "trip")
        edit = json.dumps(dict(op="split", shape="Cloth", morph="Width", inside="Near", outside="Far",
                               mask={"axis": {"start": [0, -1, 0], "end": [0, 2, 0], "radius": 2}}))
        recipe, archive = self.root / "edit.json", self.root / "project.zip"
        report = call("--action", edit, "--recipe-out", str(recipe))
        self.assertEqual(report["basis"], "bodySlideSource")
        self.assertEqual(report["sources"]["targets"]["Cloth"], "Bra")
        self.assertEqual(report["changed"], [["Cloth", "Near"], ["Cloth", "Far"]])
        base.extend(["--recipe", str(recipe)])
        call("--title", "Trial", "--package", str(archive), "--build-zip", str(archive), fail=True)
        call("--title", "Trial", "--package", str(archive), "--build-zip", str(self.lib/"out.zip"), fail=True)
        call("--title", "Trial", "--package", str(archive), "--recipe-out", str(recipe), fail=True)
        call("--title", "Trial", "--package", str(archive), "--recipe-out", str(archive), fail=True)
        call("--combine", "Far", fail=True)
        call("--package", str(archive), fail=True)
        self.assertFalse(archive.exists())
        second = call("--title", "Trial", "--package", str(archive), "--shape", "Cloth",
                      "--morph", "Near", "--combine", "Far", "--amount", "-0.5",
                      "--reference", "Width", "--sparse", "--weight", "0")
        self.assertEqual(second["metrics"]["maxShift"], 0)
        self.assertEqual(second["field"]["vertexCount"], 9)
        self.assertTrue(archive.is_file())
        self.assertEqual(second["sources"], report["sources"])

    def test_field_precision_keeps_recipe_and_raw_delta_separate_from_compiler(self):
        p = self.project()
        delta = np.zeros((9, 3), dtype=np.float32)
        delta[2] = [.00009, .0001, 2.]
        p.editor.apply(dict(op="replace", shape="Cloth", morph="Width", indices=[2], deltas=delta[2].tolist()))
        recipe = p.editor.recipe()
        raw = p.preview("Cloth", "Width")["effective"]
        np.testing.assert_array_equal(raw, delta)
        loaded = p.preview("Cloth", "Width", precision="bodyslide")["effective"]
        np.testing.assert_array_equal(loaded, osd.build_offsets(raw))
        trip = p.preview("Cloth", "Width", precision="trip")["effective"]
        np.testing.assert_array_equal(trip, osd.trip_offsets(loaded.astype("f")))
        self.assertEqual(recipe, p.editor.recipe())
        with self.assertRaises(ValueError):
            p.preview("Cloth", "Width", precision="invalid")

    def test_build_releases_viewer_lock_and_rejects_foreign_parameters(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event
        from morphbench.gui.field_service import FieldService
        service = FieldService(common.MorphBench(common.config(self.root)))
        roots = [str(self.lib), str(self.second)]
        self.preset('<SetSlider name="Width" size="big" value="45"/>')
        listing = service.request(dict(op="catalog", roots=roots, presets=True))
        request = dict(op="project", roots=roots, preset=listing["presets"][0], **listing["projects"][0])
        with self.assertRaises(ValueError):
            service.request({**request, "preset": {**request["preset"], "sha256": None}})
        ws = service.request(request)
        self.assertEqual(ws["preset"]["name"], "Test")
        build = dict(op="build", id=ws["id"], recipe=ws["recipe"])
        with self.assertRaises(ValueError):
            service.request(dict(build, executable="other.exe"))
        waiting, finish = Event(), Event()

        def fake(project, *, read_guard):
            self.assertFalse(read_guard.locked())
            waiting.set()
            self.assertTrue(finish.wait(5))
            self.assertEqual(project.editor.recipe(), ws["recipe"])
            return batch.BodySlideBuild({}, b"zip", ())

        with (patch("morphbench.gui.field_service.build_project", fake),
              ThreadPoolExecutor(max_workers=1) as worker):
            result = worker.submit(service.request, build)
            try:
                self.assertTrue(waiting.wait(5))
                with self.assertRaisesRegex(ValueError, "already running"):
                    service.request(build)
                self.assertEqual(service.request({"op": "close", "id": ws["id"]}), {})
            finally:
                finish.set()
            self.assertEqual(result.result()["zip"], "emlw")
        service.close()

    @patch.object(studio, "_run", studio_result)
    def test_field_workspace_zip_and_preview_keep_original_indices(self):
        from base64 import b64decode
        from morphbench.gui.field_service import FieldService
        service = FieldService(common.MorphBench(common.config(self.root)))
        roots = [str(self.lib), str(self.second)]
        [entry] = service.request(dict(op="catalog", roots=roots))["projects"]
        ws = service.request(dict(op="project", roots=roots, **entry))
        self.assertEqual(ws["shapes"][0]["visibleCounts"], [8, 8])
        payload = dict(id=ws["id"], recipe=ws["recipe"])
        self.assertNotIn("UV", ws["shapes"][0]["fields"])
        edits = [dict(op="gain", shape=s, morph="Width", amount=-.25) for s in ("Body", "Cloth")]
        ws["recipe"]["operations"] = edits
        for weight in (0, 100):
            view = service.request(dict(payload, op="preview", shape="Cloth", morph="Width",
                                        amount=1, weight=weight, mask={}))
            self.assertEqual(view["shapes"][1]["metrics"]["maxShift"], .25)
        project = self.project()
        project.editor.apply(edits)
        output = dict(payload, op="package", title="Study")
        self.assertEqual(b64decode(service.request(output)["zip"]), project.archive("Study"))
        self.osd.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "Source changed"):
            service.request(output)

    @patch.object(studio, "_run", studio_result)
    def test_layers_and_written_overlay(self):
        p = self.project()
        self.assertEqual(p.editor.names("Body"), ["Width"])
        self.assertEqual(p.editor.get("Cloth", "Width")["deltas"], [0, 1, 0])
        self.assertEqual(p.editor.get("Body", "Width")["deltas"], [0, 2, 0])
        self.assertEqual(p.visible_rows("Body", 0).tolist(), [0, 1, 2, 3, 5, 6, 7, 8])
        p.editor.apply([{"op": "gain", "shape": s, "morph": "Width", "amount": -.25}
                        for s in ("Body", "Cloth")])
        output = p.export("Study", self.root/"result.zip")
        with ZipFile(output) as z:
            self.assertEqual(len(z.infolist()), 3)
            self.assertFalse(any(n.endswith(".nif") for n in z.namelist()))
            z.extractall(self.root/"scratch")
        overlay = self.root/"scratch/CalienteTools/BodySlide"
        library = bs.Library([overlay, self.lib, self.second])
        [entry] = [x for x in library.catalog() if x["project"] == "Study"]
        check = library.open(**entry)
        self.assertEqual(check.reserved, {"Crop", "UV"})
        self.assertEqual(check.editor.get("Body", "Width")["deltas"], [0, 1.5, 0])
        self.assertEqual(check.editor.get("Cloth", "Width")["deltas"], [0, .75, 0])
        self.assertEqual(ET.parse(next(overlay.rglob("*.xml"))).find("Group/Member").get("name"), "Study")
        self.assertNotIn(str(self.root), str(p.editor.recipe()))
        with self.assertRaises(FileExistsError):
            p.export("Study", output)
        with self.assertRaises(ValueError):
            p.export("NeverNude", self.root/"new.zip")
        with self.assertRaises(ValueError):
            p.export("Study", self.lib/"new.zip")
        p.editor.check_files()
        self.osd.write_bytes(b"new")
        with self.assertRaisesRegex(ValueError, "Source changed"):
            p.archive("Study")

    def test_higher_priority_file_appearing_during_the_edit_invalidates_output(self):
        project = self.project()
        project.editor.apply(dict(op="gain", shape="Body", morph="Width", amount=-.1))
        winner = self.lib / self.osd.relative_to(self.second)
        winner.parent.mkdir(parents=True)
        winner.write_bytes(self.osd.read_bytes() + b"changed")
        with self.assertRaisesRegex(ValueError, "priority"):
            project.archive("Changed")

    def test_project_excludes_zapped_vertex_from_the_displayed_peak(self):
        p = self.project()
        p.editor.apply(dict(op="gain", shape="Body", morph="Width", amount=-.5))
        self.assertEqual(p.editor.preview("Body", "Width")["metrics"]["maxShift"], 1)
        self.assertEqual(p.preview("Body", "Width", weight=100)["metrics"]["maxShift"], 0)
        np.testing.assert_equal(p.editor.get("Body", "Width")["indices"], [4])
        with self.assertRaises(ValueError):
            p.preview("Body", "Width", weight=50)

    def test_xml_and_unsafe_paths(self):
        for text in ["../escape", "Body/../foo", "Data/", "NUL.nif", "AUX .nif", "CONIN$", "LPT².osp",
                     "C\nB.osp", "x/COM1.txt", r"D:\target", "/root", r"\\share\foo"]:
            with self.subTest(path=text), self.assertRaises(ValueError):
                bs.relative(text)
        for modified in ['<!DOCTYPE root>' + SOURCE, SOURCE.replace("Body</DataFolder>", "../Body</DataFolder>"),
                         SOURCE.replace("SkinWidth</Data>", "Missing</Data>"), SOURCE.replace('target="Bra"', 'target="Skin"')]:
            self.osp.write_text(modified, encoding="utf-8")
            with self.assertRaises(ValueError):
                self.project()

    def test_never_treat_uv_or_zap_as_spatial_outputs(self):
        for reserved in ("Crop", "UV"):
            p = self.project()
            p.editor.apply(dict(op="gain", shape="Body", morph="Width", target=reserved, amount=.5))
            with self.assertRaises(ValueError):
                p.archive("Another")

    def test_remap_rejects_same_count_with_changed_connectivity_or_pose(self):
        p = self.project()
        body, cloth = self.mesh.shapes.values()
        keep = p.visible_rows("Body", 0)
        faces = body.tris[~(body.tris == 4).any(axis=1)]
        after = common.Shape("Body", body.verts[keep], faces - (faces > 4), None, None, {})
        rebuilt = common.model(after, cloth)
        self.assertEqual(p.compare_build(rebuilt, 0)["Body"]["built"], 8)
        after.tris[0] = np.roll(after.tris[0], 1)
        self.assertEqual(p.compare_build(rebuilt, 0)["Body"]["built"], 8)
        after.tris[0] = after.tris[0, ::-1]
        with self.assertRaisesRegex(ValueError, "topology"):
            p.compare_build(rebuilt, 0)
        after.tris[0] = after.tris[0, ::-1]
        after.verts[0, 0] += .2
        with self.assertRaisesRegex(ValueError, "pose"):
            p.compare_build(rebuilt, 0)
        after.tris[0, 0] += 1
        with self.assertRaisesRegex(ValueError, "topology"):
            p.compare_build(rebuilt, 0)

    def test_osd_binary_layout_and_corruption(self):
        # One record with a single nonzero vector on vertex 1, generated independently.
        blob = bytes.fromhex("0044534f 01000000 01000000 0141 0100 0100 0000803f 00000000 00000000")
        self.assertEqual(osd.encode({"A": [[0., 0, 0], [1., 0, 0]]}), blob)
        records = osd.records(blob)
        self.assertEqual(osd.read_field(records, "A", "S", "M", 2).indices.tolist(), [1])
        with self.assertRaises(ValueError):
            osd.read_field(records, "A", "S", "M", 1)
        for bad in [b"bad", blob[:-1], blob+b"\0", b"BAD!"+blob[4:], blob[:8]+b"\2\0\0\0"+blob[12:]*2]:
            with self.assertRaises(ValueError):
                osd.records(bad)

    def test_osd_component_threshold_is_distinct_from_trip_quantization(self):
        tiny = np.nextafter(np.float32(.0001), np.float32(0))
        raw = np.array([[tiny, -tiny, 0], [.0001, -.0001, -2], [.16, -.16, tiny]], dtype=np.float32)
        before = raw.copy()
        src = osd.read_field(osd.records(osd.encode({"A": raw})), "A", "S", "M", 3)
        np.testing.assert_array_equal(src.offsets, raw)
        loaded = osd.build_offsets(src.offsets)
        np.testing.assert_array_equal(raw, before)
        np.testing.assert_array_equal(loaded[0], [0, 0, 0])
        np.testing.assert_array_equal(loaded[1], raw[1])
        self.assertEqual(loaded[2, 2], 0.)
        step = np.float32(2 / 32767)
        np.testing.assert_array_equal(osd.trip_offsets(loaded)[1], [step, -step, -2])
        # A quantized component below the OSD threshold remains legitimate in TRIP.
        self.assertLess(step, tiny)

    def test_project_tools_are_only_needed_by_the_operations_that_run_them(self):
        with patch.object(batch.tool, "run_hidden") as launch:
            p = self.project()
            stage = self.root / "unchanged"
            batch._stage_project(p, stage)
            self.assertTrue((stage / "SliderSets/MorphBench.osp").is_file())
            with self.assertRaisesRegex(FileNotFoundError, r"BodySlide\.exe.*6\.2\.0"):
                p.build()
            p.editor.apply(dict(op="gain", shape="Body", morph="Width", amount=.25))
            target = self.root / "Edited.zip"
            with self.assertRaisesRegex(FileNotFoundError, r"OutfitStudio\.exe.*6\.2\.0"):
                p.export("Edited", target)
            self.assertFalse(target.exists())
            with self.assertRaisesRegex(FileNotFoundError, r"OutfitStudio\.exe"):
                batch._stage_project(p, self.root / "edited")
            self.assertTrue(p.editor.changed)
            launch.assert_not_called()

    def test_outfit_studio_authoring_requires_a_verified_external_result(self):
        p = self.project()
        p.editor.apply(dict(op="gain", shape="Body", morph="Width", amount=.25))
        (self.lib / "OutfitStudio.exe").write_bytes(b"unrecognized binary")
        with patch.object(studio.tool, "run_hidden") as run:
            with self.assertRaisesRegex(ValueError, "OutfitStudio.exe"):
                p.archive("Study")
            run.assert_not_called()
        folder = self.root / "fake"
        with patch.object(studio.tool, "stage_tool", return_value=(folder, None)), \
                patch.object(studio.tool, "run_hidden") as run:
            with self.assertRaisesRegex(ValueError, "Outfit Studio"):
                p.archive("Study")
            self.assertEqual(run.call_args.args[0][1:], ["--automation", "Transfer"])
            program = ET.parse(folder / "Automations/Transfer.xml")
            self.assertEqual([step.get("type") for step in program.findall("Step")],
                             ["AddProject", "ImportSliderData", "SaveProject"])
            self.assertNotIn("Study", ET.tostring(program.getroot(), encoding="unicode"))

    def test_studio_silent_skip_bad_link_and_unrequested_change_block_export(self):
        p = self.project()
        p.editor.apply(dict(op="gain", shape="Body", morph="Width", amount=.25))
        for fault in ("skip", "data", "settings", "path", "target", "missing"):
            with self.subTest(fault=fault):
                def damaged(project, stem, data):
                    tree, fields = studio_result(project, stem, data)
                    if fault == "skip":
                        return ET.fromstring(SOURCE), fields
                    if fault == "data":
                        return tree, osd.records(self.osd.read_bytes())
                    if fault == "settings":
                        tree.find(".//Slider[@name='Crop']").set("small", "0")
                    if fault == "path":
                        tree.find(".//Data[@name='SkinWidth']").set("local", "false")
                    if fault == "target":
                        tree.find(".//Shape").set("target", "Other")
                    if fault == "missing":
                        fields.clear()
                    return tree, fields
                target = self.root / "broken.zip"
                with patch.object(studio, "_run", damaged), self.assertRaisesRegex(ValueError, "Outfit Studio"):
                    p.export("Study", target)
                self.assertFalse(target.exists())

    def test_body_slide_does_not_run_an_unrecognized_binary_or_trust_exit_zero(self):
        p = self.project()
        (self.lib / "BodySlide.exe").write_bytes(b"unrecognized binary")
        with patch.object(batch.tool, "run_hidden") as launch:
            with self.assertRaisesRegex(ValueError, "6.2.0"):
                p.build()
            launch.assert_not_called()
        folder = self.root / "output"
        folder.mkdir()
        with self.assertRaisesRegex(ValueError, "two weight"):
            batch._readback(p, folder, batch._outputs(p))
        with patch.object(batch.tool, "run_hidden") as launch:
            launch.side_effect = batch.tool.subprocess.TimeoutExpired(["BodySlide"], 1)
            with self.assertRaisesRegex(RuntimeError, "timed out"):
                batch.tool.run(folder, folder, None)
            launch.side_effect = batch.tool.subprocess.CalledProcessError(17, ["BodySlide"])
            with self.assertRaisesRegex(RuntimeError, "17"):
                batch.tool.run(folder, folder, None)

    @patch.object(studio, "_run", studio_result)
    def test_staging_limits_scope_to_selected_inputs_and_edited_fields(self):
        self.preset('<SetSlider name="Width" size="both" value="25"/>')
        extra = self.lib / "ShapeData" / "Ignored.osd"
        extra.write_bytes(b"not referenced")
        p = self.project().with_preset("Control.xml", "Test")
        p.editor.apply(dict(op="gain", shape="Body", morph="Width", amount=.25))
        stage = self.root / "private"
        batch._stage_project(p, stage)
        self.assertEqual({f.relative_to(stage).as_posix() for f in stage.rglob("*") if f.is_file()},
                         {"SliderSets/MorphBench.osp", "Selected.xml", "ShapeData/Body/Shape.nif",
                          "ShapeData/Body/Original.osd", "ShapeData/Base/Base.osd", "ShapeData/Body/MorphBench.osd"})
        preset = ET.parse(stage / "Selected.xml").find("Preset")
        self.assertEqual(preset.get("name"), "MorphBench")
        self.assertEqual(preset.find("SetSlider").get("value"), "25")
        fresh = bs.Library([stage]).open("MorphBench.osp", "MorphBench")
        np.testing.assert_array_equal(fresh.editor.delta("Body", "Width"), p.editor.delta("Body", "Width"))

    def test_build_rejects_wrong_output_and_unsupported_single_weight(self):
        for output in ('<OutputFile GenWeights="false">', '<OutputFile PreventMorphFile="true">',
                       '<OutputFile KeepZappedShapes="true">'):
            self.osp.write_text(SOURCE.replace("<OutputFile>", output), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "paired"):
                self.project().build()
        self.osp.write_text(SOURCE.replace("meshes", "scripts"), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "paired"):
            self.project().build()

    def test_shared_trip_fails_if_even_one_component_differs_from_prediction(self):
        from morphbench.morphs import Morph, MorphSet
        p = self.project()
        trip = MorphSet(self.root / "Test.tri", "TRIP", {
            "Cloth": {"Width": Morph("Width", "Cloth", np.array([4]), np.array([[0., 1., 0.]], dtype="f"))}})
        report = {"Cloth": {}, "Body": {}}
        p._compare_fields(report, trip)
        self.assertEqual(report["Cloth"]["fields"]["Width"], 0.)
        trip.get("Cloth", "Width").offsets[0, 1] = np.nextafter(np.float32(1), np.float32(0))
        with self.assertRaisesRegex(ValueError, "TRIP"):
            p._compare_fields(report, trip)
