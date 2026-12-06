"""Export one local EasyEDA Pro folder project to an immutable batch directory."""
import argparse
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
import zipfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from boardpack import build_package


def fingerprint(data):
    return hashlib.sha256(data).hexdigest()


def save_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def cli_path(override):
    candidates = [override, os.environ.get("EASYEDA_CLI"), shutil.which("lceda-pro"),
                  shutil.which("easyeda-pro"), Path(os.getenv("LOCALAPPDATA", ".")) /
                  "pcb-fpga-tools/EasyEDAPro/easyeda-pro.exe"]
    for path in candidates:
        if path and Path(path).is_file():
            return str(Path(path).resolve())
    raise ValueError("请安装嘉立创专业版 4.1.70 或以上，然后用 --cli 指定可执行文件")


def call(exe, *args, timeout=155):
    proc = subprocess.run([exe, *args], capture_output=True, timeout=timeout)
    try:
        result = json.loads(proc.stdout.decode("utf-8-sig").strip())
    except (ValueError, UnicodeError) as exc:
        raise ValueError("CLI 没有返回 JSON：" + proc.stderr.decode("utf-8", "replace")[-600:]) from exc
    if not result.get("ok") or proc.returncode:
        raise ValueError("嘉立创 CLI：" + json.dumps(result.get("error", result),
                                                   ensure_ascii=False)[:1200])
    return result.get("value")


def geometry(raw, target):
    """The official OBJ export is usually a zipped OBJ and one material library."""
    if not zipfile.is_zipfile(io.BytesIO(raw)):
        if not any(line.startswith(b"v ") for line in raw.splitlines()):
            raise ValueError("3D 导出既非 OBJ 也非 OBJ ZIP")
        (target / "board.obj").write_bytes(raw)
        return
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        if sum(f.file_size for f in z.infolist()) > 96 * 1024**2:
            raise ValueError("OBJ 压缩包解压后过大")
        for ext in ("obj", "mtl"):
            matches = [n for n in z.namelist() if n.lower().endswith("." + ext) and not n.startswith("__MACOSX/")]
            if not matches and ext == "mtl":
                continue
            if len(matches) != 1:
                raise ValueError(f"整板 Outfit 模式需要一个 {ext} 文件，实际 {len(matches)} 个")
            (target / ("board." + ext)).write_bytes(z.read(matches[0]))


def project_hashes(project):
    suffixes = {".eprj3", ".esch2", ".epcb2", ".ecfg", ".epan2"}
    return {p.relative_to(project.parent).as_posix(): fingerprint(p.read_bytes())
            for p in sorted(project.parent.rglob("*")) if p.is_file() and p.suffix in suffixes}


def export(project, profile, bindings, output, exe, pcb=None, sheet=None, raw_only=False):
    project, profile, bindings, output = map(Path, (project, profile, bindings, output))
    if output.exists():
        raise ValueError("目标已存在，请为新批次指定新目录")
    if not project.is_file() or project.suffix.lower() != ".eprj3":
        raise ValueError("请选择本地 .eprj3 文件夹工程入口")
    project = project.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    before = project_hashes(project)
    # Let the EDA editor synchronise with a private copy while the author's files stay intact.
    with tempfile.TemporaryDirectory(prefix="pcb-fpga-eda-") as work, tempfile.TemporaryDirectory(
            dir=output.parent, prefix=".eda-export-") as staging:
        copy = Path(work) / project.stem
        for relative in before:
            p = copy / relative
            p.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(project.parent / relative, p)
        # Folder projects may reference project-local libraries or other assets.
        for folder in ("lib", "library", "libraries", "resources", "assets", "blob", "blobs"):
            source = project.parent / folder
            if source.is_dir():
                shutil.copytree(source, copy / folder, dirs_exist_ok=True)
        target = Path(staging) / "batch"
        target.mkdir()
        opened = call(exe, "open", "--headless", "true", "--path", str(copy / project.name))
        sid = opened["sessionId"]
        if Path(opened["path"]).resolve() != (copy / project.name).resolve():
            raise ValueError("CLI 打开的工程路径不匹配")
        try:
            def invoke(part):
                params = json.dumps(dict(part=part, pcb=pcb, sheet=sheet))
                return call(exe, "invoke", "--session", sid, "--code-file", str(HERE / "export-session.js"),
                            "--args", params, "--timeout", "120000")
            # Newly opened windows can report success before the extension API is ready.
            deadline = time.monotonic() + 45
            while True:
                try:
                    info = invoke("info")
                    break
                except ValueError as exc:
                    if time.monotonic() >= deadline or not any(
                        word in str(exc) for word in ("工程尚未就绪", "当前会话没有工程")
                    ):
                        raise
                    time.sleep(1)
            original = target / "original"
            original.mkdir()
            records = {}
            for part in ("netlist", "placements", "geometry"):
                file = invoke(part)
                data = b"".join(base64.b64decode(c, validate=True) for c in file["chunks"])
                if not data or len(data) != file["size"]:
                    raise ValueError(part + " 文件不完整")
                filename = {"geometry": "geometry.zip" if zipfile.is_zipfile(io.BytesIO(data)) else "geometry.obj",
                            "placements": "placements.csv", "netlist": "netlist.net"}[part]
                (original / filename).write_bytes(data)
                records[part] = dict(name=file["name"], path="original/" + filename, sha256=fingerprint(data))
                if part == "geometry":
                    geometry(data, target)
                else:
                    (target / filename).write_bytes(data)
            if project_hashes(project) != before:
                raise ValueError("导出期间源工程已改变，请重新发起同版本批次")
            source = json.loads(profile.read_text("utf-8-sig"))
            source.update(exporterVersion="EasyEDA Pro " + info["editor"],
                          source=f"嘉立创专业版导出 · {info['project']} / {info['pcb']} / {info['page']}",
                          batchId=str(uuid.uuid4()), projectSource=before, editorDocuments=info)
            save_json(target / "source.json", source)
            shutil.copyfile(bindings, target / "bindings.json")
            batch = {k:source[k] for k in ("boardId", "revision", "batchId")}
            batch["assets"] = {n:fingerprint((target/n).read_bytes()) for n in
                               ("placements.csv", "netlist.net", "board.obj", "board.mtl") if (target/n).exists()}
            save_json(target / "batch.json", dict(batch, original=records))
            if not raw_only:
                build_package(target, target / (source["revision"] + ".board.zip"))
            target.rename(output)
        finally:
            call(exe, "session", "close", "--session", sid, "--destroy")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project")
    parser.add_argument("profile", help="包含尺寸、基准点、模型坐标系、修订的 source.json")
    parser.add_argument("bindings")
    parser.add_argument("output", help="新批次目录（必须尚未存在）")
    parser.add_argument("--cli")
    parser.add_argument("--pcb", help="PCB 名称或 UUID；有多个 PCB 时必填")
    parser.add_argument("--sheet", help="原理图页名称或 UUID；有多页时必填")
    parser.add_argument("--raw-only", action="store_true", help="只保留工厂原始导出，供首次配置坐标变换")
    args = parser.parse_args()
    export(args.project, args.profile, args.bindings, args.output, cli_path(args.cli),
           args.pcb, args.sheet, args.raw_only)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError, subprocess.TimeoutExpired) as exc:
        sys.exit(str(exc))
