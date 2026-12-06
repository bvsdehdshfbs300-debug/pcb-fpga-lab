"""Native Linux tools or the default Windows WSL2 distribution."""
from __future__ import annotations

import functools
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import tempfile
import threading
import time
import warnings
import xml.etree.ElementTree as ET


HERE = Path(__file__).resolve().parent
INPUTS = {"clk_i": 1, "rst_i": 1, "key_i": 1, "sw_i": 1}
OUTPUTS = {"led_o": 1, "spare_o": 1, "seg_o": 7, "digit_o": 1, "count_o": 4, "stable_o": 1}
BUILD_LOCK = threading.Lock()


@contextmanager
def build_directory(parent):
    # On Windows WSL can hold the translated working directory briefly after exit.
    path = Path(tempfile.mkdtemp(prefix="build-", dir=parent))
    try:
        yield path
    finally:
        for pause in (0.02, 0.1, 0.3, 0.5, None):
            try:
                shutil.rmtree(path)
                break
            except PermissionError:
                if pause is None:
                    warnings.warn(f"编译临时目录仍被占用：{path}", ResourceWarning)
                    break
                time.sleep(pause)


def command(directory: Path, *args: str) -> list[str]:
    if os.name != "nt":
        return list(args)
    if not shutil.which("wsl.exe"):
        raise RuntimeError("Windows 需要先安装 WSL2 Ubuntu 和 Verilator、g++、make、iverilog。")
    prefix = ["wsl.exe"]
    if os.getenv("PCB_LAB_DISTRO"):
        prefix.extend(["-d", os.environ["PCB_LAB_DISTRO"]])
    return [*prefix, "--cd", str(directory.resolve()), "--exec", *args]


def run(directory: Path, *args: str, timeout=120):
    try:
        result = subprocess.run(command(directory, *args), cwd=directory,
                                capture_output=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError(f"执行 {args[0]} 失败，请检查本地工具链：{exc}") from exc
    if result.returncode:
        details = (result.stderr + result.stdout).decode("utf-8", "replace")
        raise ValueError(f"{args[0]} 返回 {result.returncode}：{details[-2500:]}")
    return result.stdout.decode("utf-8", "replace")


@functools.lru_cache(maxsize=1)
def engine_version():
    return run(HERE, "verilator", "--version", timeout=10).strip()


def check_source(source):
    if not isinstance(source, str) or not 0 < len(source.encode()) <= 65536:
        raise ValueError("本地 RTL 须为 1–65536 字节的单文件 UTF-8 文本")
    # This is a supported-language check for a trusted local design, not isolation.
    if re.search(r"(?i)(?:/\*|//)\s*(?:verilator|synopsys|synthesis)\b", source):
        raise ValueError("当前 RTL 接口不接受工具专用指令")
    code = re.sub(r"/\*.*?\*/|//[^\n]*", " ", source, flags=re.S)
    code = re.sub(r"^\s*`timescale\s+\d+\s*(?:[munpf]?s)\s*/\s*\d+\s*(?:[munpf]?s)\s*$", "", code, flags=re.M)
    if re.search(r'[`$#"\\]|\b(initial|final|import|export|bind|forever|while|force|release)\b', code):
        raise ValueError("当前支持单文件、无延时的组合与同步 RTL；请移除文件指令、系统任务、延时或不支持的语法")


def check_ports(directory):
    tree = ET.parse(directory / "ports.xml")
    widths = {node.get("id"): abs(int(node.get("left", 0)) - int(node.get("right", 0))) + 1
              for node in tree.findall(".//typetable/basicdtype")}
    actual = {node.get("name"): (node.get("dir"), widths.get(node.get("dtype_id")))
              for node in tree.findall(".//module[@name='top']/var[@dir]")}
    expected = {name: ("input", width) for name, width in INPUTS.items()}
    expected.update({name: ("output", width) for name, width in OUTPUTS.items()})
    for name in sorted(set(expected) | set(actual)):
        if actual.get(name) != expected.get(name):
            raise ValueError(f"top.v 端口 {name} 方向或位宽不符：预期 {expected.get(name)}，实际 {actual.get(name)}")


def runner_bytes():
    return (HERE / "runner.cpp").read_text(encoding="utf-8").encode()


def build(source):
    check_source(source)
    runner = runner_bytes()
    fingerprint = hashlib.sha256(b"\0".join([engine_version().encode(), source.encode(), runner,
                                            b"pcb-fpga-abi-v1"])).hexdigest()
    builds = Path(os.getenv("PCB_LAB_CACHE", Path(tempfile.gettempdir()) / "pcb-fpga-builds")).resolve()
    builds.mkdir(parents=True, exist_ok=True)
    destination = builds / fingerprint
    with BUILD_LOCK:
        if (destination / "obj_dir/model").is_file():
            return destination
        with build_directory(builds) as work:
            (work / "top.v").write_bytes(source.encode())
            (work / "runner.cpp").write_bytes(runner)
            run(work, "verilator", "--xml-only", "--xml-output", "ports.xml", "--top-module", "top", "top.v")
            check_ports(work)
            run(work, "verilator", "--cc", "--exe", "--build", "-j", "2",
                "--top-module", "top", "-o", "model", "top.v", "runner.cpp")
            publish = work / "publish"
            (publish / "obj_dir").mkdir(parents=True)
            shutil.copy2(work / "obj_dir/model", publish / "obj_dir/model")
            try:
                publish.rename(destination)
            except OSError:
                if not (destination / "obj_dir/model").is_file():
                    raise
    return destination


def model_program(design, source):
    """Resolve reviewed built-ins to a verified native executable when available."""
    bundled = HERE / "bin/windows-x86_64"
    manifest_file = bundled / "manifest.json"
    if (os.name == "nt" and platform.machine().lower() in ("amd64", "x86_64")
            and manifest_file.exists() and not os.getenv("PCB_LAB_FORCE_BUILD")):
        manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
        entry = manifest["models"].get(design)
        if (entry and isinstance(source, str) and
                entry["rtl_sha256"] == hashlib.sha256(source.encode()).hexdigest() and
                manifest["runner_sha256"] == hashlib.sha256(runner_bytes()).hexdigest()):
            exe = bundled / (design + ".exe")
            if not exe.is_file() or hashlib.sha256(exe.read_bytes()).hexdigest() != entry["exe_sha256"]:
                raise ValueError(f"预编译 {design}.exe SHA-256 校验失败；请重新解压发布包或从源码构建")
            return bundled, [str(exe)], manifest["engine"], "windows-x86_64"
    directory = build(source)
    return directory, command(directory, "./obj_dir/model"), engine_version(), "local-build"
