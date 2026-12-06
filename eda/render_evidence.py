"""Capture PCB and schematic canvases from a temporary EasyEDA Pro project copy."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import shutil
import struct
import tempfile
import time

from export_project import HERE, call, cli_path, project_hashes, save_json


RENDER = """
const args = __CLI__.args;
const doc = args.doc;
const tab = await eda.dmt_EditorControl.openDocument(doc.uuid);
if (!tab || !await eda.dmt_EditorControl.waitForDocumentReady(doc.uuid, 30000)) throw Error("文档未就绪");
await eda.dmt_EditorControl.activateDocument(tab);
const active = await eda.dmt_SelectControl.getCurrentDocumentInfo();
if (!active || active.uuid !== doc.uuid) throw Error("文档不匹配");
const bounds = await eda.dmt_EditorControl.zoomToAllPrimitives(tab);
await new Promise(resolve => setTimeout(resolve, 700));
const image = args.part === "pcb" ? await eda.dmt_EditorControl.getCurrentRenderedAreaImage(tab)
    : await eda.sch_ManufactureData.getPngFile("schematic", {width: 2400});
if (!image || !image.size) throw Error("画布未返回图像");
const data = new Uint8Array(await image.arrayBuffer());
const chunks = [];
for (let n = 0; n < data.length; n += 24576) chunks.push(btoa(String.fromCharCode(...data.subarray(n, n+24576))));
return {chunks, bounds, type:image.type,doc:doc.name, uuid:doc.uuid,size:image.size};
"""


def capture(project, output, exe):
    before = project_hashes(project)
    with tempfile.TemporaryDirectory(prefix="pcb-capture-") as scratch:
        working = Path(scratch)
        replica = working / "copy"
        shutil.copytree(project.parent, replica)
        entry = replica / project.name
        script = working / "render.js"
        script.write_text(RENDER, encoding="utf-8")
        opened = call(exe, "open", "--headless", "true", "--path", str(entry))
        sid = opened["sessionId"]
        try:
            if Path(opened["path"]).resolve() != entry.resolve():
                raise ValueError("打开的工程与临时副本不符")
            def invoke(code_file, arguments):
                return call(exe, "invoke", "--session", sid, "--code-file", str(code_file),
                            "--args", json.dumps(arguments), "--timeout", "60000", timeout=75)
            deadline = time.monotonic() + 45
            while True:
                try:
                    info = invoke(HERE / "export-session.js", {"part": "info"})
                    break
                except ValueError as exc:
                    if time.monotonic() >= deadline or not any(s in str(exc) for s in ("尚未就绪", "没有工程")):
                        raise
                    time.sleep(1)
            output.mkdir(parents=True, exist_ok=True)
            info["source_project"] = project.name
            info["project_source_sha256"] = before
            info["method"] = {"pcb": "dmt_EditorControl.zoomToAllPrimitives / getCurrentRenderedAreaImage",
                              "schematic": "sch_ManufactureData.getPngFile"}
            info["canvases"] = {}
            for kind in ("pcb", "schematic"):
                prefix = "pcb" if kind == "pcb" else "page"
                document = {"name": info[prefix], "uuid": info[prefix + "Uuid"]}
                captured = invoke(script, {"part": kind, "doc": document})
                data = b"".join(base64.b64decode(c, validate=True) for c in captured.pop("chunks"))
                if len(data) != captured["size"] or data[:8] != b"\x89PNG\r\n\x1a\n":
                    raise ValueError(f"{kind} 返回了非 PNG 数据：{captured}")
                name = f"eda-{kind}.png"
                (output / name).write_bytes(data)
                info["canvases"][name] = dict(captured, sha256=hashlib.sha256(data).hexdigest(),
                                             dimensions=struct.unpack(">II", data[16:24]))
            if project_hashes(project) != before:
                raise RuntimeError("抓图期间源工程发生变化")
            save_json(output / "eda-render.json", info)
        finally:
            call(exe, "session", "close", "--session", sid, "--destroy")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--cli")
    opts = parser.parse_args()
    capture(opts.project.resolve(), opts.output.resolve(), cli_path(opts.cli))
