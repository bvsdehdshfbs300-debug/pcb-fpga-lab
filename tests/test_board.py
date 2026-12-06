import copy
import json
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path

from boardpack import BoardError, asset_bytes, build_package, load_package, rebind, write_zip
from boardpack.model import unpack_glb
from boardpack.parsers import calibrate, pads, placements

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT/"examples"/"boards"/"fixtures"/"A.board.zip"


class BoardTests(unittest.TestCase):
    def test_ab_changes_connectivity_only(self):
        a,b = [load_package(ROOT/"examples"/"boards"/"fixtures"/(rev+".board.zip")) for rev in "AB"]
        for f in ("board.glb","bindings.json","raw/placements.csv"):
            self.assertEqual(a["manifest"]["assets"][f],b["manifest"]["assets"][f])
        def paths(package):
            return {c["ref"]:(c["signals"][0]["port"],c["signals"][0]["via"]) for c in package["board"]["components"] if c["kind"]=="led"}
        self.assertEqual(paths(a),{"D1":("led_o",["R1"]),"D2":("spare_o",["R2"])})
        self.assertEqual(paths(b),{"D1":("spare_o",["R1"]),"D2":("led_o",["R2"])})
        self.assertEqual(a["board"]["calibration"]["errorsMm"],[0]*4)

    def test_real_editor_exports_match_project_and_routed_pad_networks(self):
        import sys
        sys.path.insert(0,str(ROOT/"eda"))
        try:
            from check_exports import check
            a,an,ap=check("A")
            b,bn,bp=check("B")
        finally:
            sys.path.pop(0)
        self.assertEqual(ap,bp)
        self.assertEqual(a["hashes"]["bindings.json"],b["hashes"]["bindings.json"])
        self.assertEqual({k for k in an if set(an[k])!=set(bn[k])},{"LED_OUT","LED_SPARE"})
        self.assertEqual([a["leds"]["D1"]["port"],b["leds"]["D2"]["port"]],["led_o","led_o"])

    def test_glb_has_reference_meshes_and_distinct_materials(self):
        model = unpack_glb(asset_bytes(EXAMPLE,"board.glb"))
        self.assertTrue({"PCB","D1","D2","SW1","DS1","U1"}<={m["name"] for m in model["meshes"]})
        self.assertGreaterEqual(len(model["materials"]),10)

    def test_utf16_tsv_and_mil_csv_and_duplicates(self):
        for data in ["Designator\tMid X\tMid Y\tLayer\tRotation\nU1\t2.54mm\t0mm\tT\t90".encode("utf-16"),
                     b'Designator,Mid X(mil),Mid Y(mil),Layer,Rotation\nU1,100,0,Top,90']:
            self.assertAlmostEqual(placements(data)["U1"]["rawX"],2.54)
        with self.assertRaisesRegex(BoardError,"重复"):
            placements(b"Designator,Mid X,Mid Y,Layer,Rotation\nD1,1,1,Top,0\nD1,2,2,Top,0")

    def test_ambiguous_net_names_and_repeated_pins(self):
        for text in ("*NET*\n*SIGNAL* OUT\nU1.1\n*SIGNAL* OUT\nU1.2",
                     "*NET*\n*SIGNAL* OUT\nU1.1\n*SIGNAL* IN\nU1.1"):
            with self.assertRaisesRegex(BoardError,"重复"):
                pads(text.encode())

    def test_calibration_offset_mirror_and_bad_units(self):
        pts = {"A":{"rawX":10,"rawY":20},"B":{"rawX":20,"rawY":20},"C":{"rawX":10,"rawY":30}}
        targets=[dict(ref=r,target=list(p)) for r,p in zip(pts,[(10,0),(0,0),(10,10)])]
        report,transform = calibrate(pts,targets)
        self.assertTrue(report["mirrored"])
        self.assertEqual(transform(12,25),[8,5])
        targets[1]["target"]=[-90,0]
        with self.assertRaisesRegex(BoardError,"单位"):
            calibrate(pts,targets)

    def test_rebind_uses_pins_and_rejects_incompatible_ports(self):
        pkg = load_package(EXAMPLE)
        binding=copy.deepcopy(pkg["bindings"])
        binding["ports"]["led_o"]["nets"],binding["ports"]["spare_o"]["nets"]=["LED_SPARE"],["LED_OUT"]
        swapped=rebind(pkg,binding)
        d1=next(c for c in swapped["board"]["components"] if c["ref"]=="D1")
        self.assertEqual(d1["signals"][0]["port"],"spare_o")
        for key,value in (("direction","input"),("width",2),("nets",["MISSING"]),("nets",["LED_OUT"])):
            bad=copy.deepcopy(binding)
            bad["ports"]["led_o"][key]=value
            with self.assertRaises(BoardError):
                rebind(pkg,bad)

    def test_drive_collision_and_missing_pin(self):
        package=load_package(EXAMPLE)
        bad=copy.deepcopy(package["bindings"])
        bad["components"]["D1"]["signalPins"]={"NO_PIN":{}}
        with self.assertRaisesRegex(BoardError,"D1.NO_PIN"):
            rebind(package,bad)
        bad=copy.deepcopy(package["bindings"])
        bad["ports"]["key_i"]["nets"]=["LED_OUT"]
        bad["ports"]["led_o"]["nets"]=["KEY_IN"]
        with self.assertRaisesRegex(BoardError,"方向"):
            rebind(package,bad)

    def test_build_is_reproducible_and_mixed_batch_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            src=base/"raw"
            shutil.copytree(ROOT/"eda"/"fixtures"/"A",src)
            out=base/"board.zip"
            build_package(src,out)
            self.assertEqual(out.read_bytes(),EXAMPLE.read_bytes())
            shutil.copyfile(ROOT/"eda"/"fixtures"/"B"/"netlist.net",src/"netlist.net")
            with self.assertRaisesRegex(BoardError,"批次"):
                build_package(src,out)
            self.assertEqual(out.read_bytes(),EXAMPLE.read_bytes())

    def test_tamper_and_missing_model_diagnostic(self):
        with tempfile.TemporaryDirectory() as temp, zipfile.ZipFile(EXAMPLE) as archive:
            base=Path(temp)
            files={name:archive.read(name) for name in archive.namelist()}
            files["raw/netlist.net"]+=b" "
            write_zip(files,base/"tampered.zip")
            with self.assertRaisesRegex(BoardError,"SHA-256"):
                load_package(base/"tampered.zip")
            src=base/"raw"
            shutil.copytree(ROOT/"eda"/"fixtures"/"A",src)
            meta=json.loads((src/"source.json").read_text(encoding="utf-8"))
            meta["modelRefs"].remove("D1")
            (src/"source.json").write_text(json.dumps(meta),encoding="utf-8")
            build_package(src,base/"missing.zip")
            board=load_package(base/"missing.zip")["board"]
            self.assertTrue(any("D1" in note and "模型" in note for note in board["diagnostics"]))
            self.assertFalse(next(c for c in board["components"] if c["ref"]=="D1")["modelPresent"])


if __name__ == "__main__":
    unittest.main()

