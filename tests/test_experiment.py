import copy
import io
import json
import unittest
import warnings
import zipfile
from pathlib import Path

from boardpack import BoardError, digest, json_bytes, load_package
from boardpack.experiment import pack_experiment, unpack_experiment


class ExperimentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).resolve().parents[1]
        cls.board = (root / "examples/boards/B.board.zip").read_bytes()
        cls.a_board = (root / "examples/boards/A.board.zip").read_bytes()
        cls.rtl = (root / "examples/rtl/counter.v").read_text(encoding="utf-8")
        loaded = load_package(cls.board)
        cls.bindings = loaded["bindings"]
        cls.record = {"format_version": 1, "design": "counter", "run_id": "roundtrip-test",
                      "board_hash": digest(cls.board), "rtl_hash": digest(cls.rtl.encode()),
                      "bindings_hash": loaded["manifest"]["assets"]["bindings.json"],
                      "events": [{"inputs":{"key_i":1}, "cycles":4, "seq":1, "tick":1}]}
        cls.vcd = "$timescale 1ns $end\n$enddefinitions $end\n#0\n"
        cls.data = pack_experiment(cls.board, cls.rtl, cls.bindings, cls.record, cls.vcd)

    @staticmethod
    def rewrite(data, change, refresh=False):
        with zipfile.ZipFile(io.BytesIO(data)) as arc:
            files = {name:arc.read(name) for name in arc.namelist()}
        change(files)
        if refresh:
            manifest = json.loads(files["manifest.json"])
            manifest["assets"] = {n:digest(v) for n,v in files.items() if n!="manifest.json"}
            files["manifest.json"] = json_bytes(manifest)
        output=io.BytesIO()
        with zipfile.ZipFile(output,"w",zipfile.ZIP_DEFLATED) as arc:
            for name,v in files.items():
                arc.writestr(name,v)
        return output.getvalue()

    def test_original_archive_preserves_exact_board_source_bindings_and_wave(self):
        result=unpack_experiment(self.data)
        self.assertEqual(result, dict(board=self.board, rtl=self.rtl, record=self.record, bindings=self.bindings))
        with zipfile.ZipFile(io.BytesIO(self.data)) as arc:
            self.assertEqual(digest(arc.read("bindings.json")),self.record["bindings_hash"])
            self.assertEqual(arc.read("wave.vcd").decode(),self.vcd)
        self.assertEqual(pack_experiment(self.board,self.rtl,self.bindings,self.record,self.vcd),self.data)

    def test_edited_binding_hash_uses_canonical_semantics(self):
        edit=copy.deepcopy(self.bindings)
        edit["ports"]["led_o"]["nets"]=["LED_SPARE"]
        edit["ports"]["spare_o"]["nets"]=["LED_OUT"]
        with self.assertRaisesRegex(BoardError,"bindings_hash"):
            pack_experiment(self.board,self.rtl,edit,self.record,self.vcd)
        record=dict(self.record, bindings_hash=digest(json_bytes(edit)))
        data=pack_experiment(self.board,self.rtl,edit,record,self.vcd)
        result=unpack_experiment(data)
        self.assertEqual(result["bindings"],edit)
        self.assertEqual(result["record"],record)

    def test_stale_hashes_rejected_even_when_outer_manifest_rebuilt(self):
        for name, replacement, field in [("board.board.zip",self.a_board,"board_hash"),
                                          ("top.v",self.rtl.encode()+b"\n","rtl_hash")]:
            with self.subTest(name=name):
                changed=self.rewrite(self.data,lambda f:f.update({name:replacement}),True)
                with self.assertRaisesRegex(BoardError,field):
                    unpack_experiment(changed)

    def test_wave_corruption_and_unknown_path_rejected(self):
        changed=self.rewrite(self.data,lambda f:f.update({"wave.vcd":b"unexpected"}))
        with self.assertRaisesRegex(BoardError,"wave.vcd"):
            unpack_experiment(changed)
        changed=self.rewrite(self.data,lambda f:f.update({"extra":"".encode()}))
        with self.assertRaisesRegex(BoardError,"路径"):
            unpack_experiment(changed)

    def test_non_archive_and_duplicate_entries_rejected(self):
        with self.assertRaises(BoardError):
            unpack_experiment(b"not a ZIP")
        out=io.BytesIO(self.data)
        with zipfile.ZipFile(out,"a") as arc, warnings.catch_warnings():
            warnings.simplefilter("ignore",UserWarning)
            arc.writestr("top.v",self.rtl)
        with self.assertRaisesRegex(BoardError,"重复"):
            unpack_experiment(out.getvalue())


if __name__=="__main__":
    unittest.main()
