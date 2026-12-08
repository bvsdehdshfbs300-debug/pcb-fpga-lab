"""Package the offline Windows x64 workbench from the source tree or unpacked kit."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
PRODUCT = "画完就跑-Windows-x64.zip"
PYTHON = "python-3.13.11-embed-amd64.zip"
PYTHON_URL = "https://www.python.org/ftp/python/3.13.11/" + PYTHON
PYTHON_HASH = "1ec066fb61ba5e8c73e29e048cd07c26850f74585e3a116005135b31b8004890"
RUNTIME_HASH = "1a33d1cd8ce738efef77f44b668407ecaa72e2ccf5f24da40b3c74b4c7cf5ec3"
MANIFEST = "release-manifest.json"
ROOT_FILES = ("README.md", "启动联调台.cmd", "启动实验台.cmd", "lab.py")
CONTENT = ("boardpack", "docs", "eda", "examples", "sim", "tests", "tools", "web")
EVIDENCE = ("out/regression", "out/batch", "out/windows-native-smoke.json")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def runtime_files():
    archive = ROOT / "release/vendor" / PYTHON
    if archive.is_file():
        if sha(archive.read_bytes()) != PYTHON_HASH:
            raise ValueError("官方嵌入包 SHA-256 校验失败")
        with ZipFile(archive) as zipped:
            files = {item: zipped.read(item) for item in zipped.namelist()}
        files["python313._pth"] = b"python313.zip\r\n.\r\n..\r\n"
    else:
        runtime = ROOT / "runtime"
        if not runtime.is_dir():
            raise ValueError(f"缺少 Python 嵌入包，请将 {PYTHON_URL} 保存到 {archive}")
        files = {item.name: item.read_bytes() for item in runtime.iterdir() if item.is_file()}
    digest = hashlib.sha256()
    for name, data in sorted(files.items()):
        digest.update(name.encode() + b"\0" + hashlib.sha256(data).digest())
    if digest.hexdigest() != RUNTIME_HASH:
        raise ValueError("嵌入运行时内容与官方发行文件及工作台路径配置不符")
    return {"runtime/" + name: data for name, data in files.items()}


def inputs():
    files = {name: (ROOT / name).read_bytes() for name in ROOT_FILES}
    for name in ("LICENSE", "LICENSE.md", "THIRD_PARTY.md"):
        if (ROOT / name).is_file():
            files[name] = (ROOT / name).read_bytes()
    for name in (*CONTENT, *EVIDENCE):
        path = ROOT / name
        paths = [path] if path.is_file() else path.rglob("*")
        for item in paths:
            relative = item.relative_to(ROOT)
            if (item.is_file() and not item.is_symlink()
                    and not any(part.startswith(".") or part == "__pycache__" for part in relative.parts)
                    and item.suffix.lower() not in {".pyc", ".pyo", ".tmp"}):
                files[relative.as_posix()] = item.read_bytes()
    files.update(runtime_files())
    return files


def verify(path):
    with ZipFile(path) as zipped:
        contents = zipped.namelist()
        manifest = json.loads(zipped.read(MANIFEST))
        hashes = manifest["files"]
        if len(contents) != len(set(contents)) or set(contents) != set(hashes) | {MANIFEST}:
            raise ValueError("发布清单与 ZIP 文件列表不一致")
        for name, expected in hashes.items():
            if sha(zipped.read(name)) != expected:
                raise ValueError(f"发布文件 SHA-256 不符：{name}")
    return len(hashes)


def build(output):
    files = inputs()
    manifest = {"format": 1, "platform": "Windows x64", "python": "3.13.11",
                "python_archive_url": PYTHON_URL, "python_archive_sha256": PYTHON_HASH,
                "files": {name: sha(data) for name, data in sorted(files.items())}}
    files[MANIFEST] = (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode()
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(prefix="pcb-release-", suffix=".tmp", dir=output.parent,
                                     delete=False) as tmp:
        staged = Path(tmp.name)
    try:
        with ZipFile(staged, "w") as zipped:
            for name, data in sorted(files.items()):
                info = ZipInfo(name, (2026, 1, 1, 0, 0, 0))
                info.create_system = 3
                info.external_attr = 0o100644 << 16
                zipped.writestr(info, data, compress_type=ZIP_DEFLATED, compresslevel=6)
        verify(staged)
        digest = sha(staged.read_bytes())
        os.replace(staged, output)
        output.with_suffix(".zip.sha256").write_bytes(f"{digest}  {output.name}\n".encode())
        return digest
    finally:
        staged.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--output", type=Path, default=ROOT / "release" / PRODUCT)
    mode.add_argument("--verify", type=Path)
    args = parser.parse_args()
    if args.verify:
        print(f"已核对 {verify(args.verify)} 个文件")
    else:
        print(f"{args.output}: {build(args.output)}")


if __name__ == "__main__":
    main()
