"""Exercise the extracted Windows kit with its bundled Python and native RTL models."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import queue
import re
import subprocess
import sys
import tempfile
import threading
from urllib.request import ProxyHandler, Request, build_opener
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.release import PRODUCT, ROOT, verify


def smoke(archive, workspace):
    count = verify(archive)
    install = workspace / "全新目录 with spaces"
    with ZipFile(archive) as zipped:
        zipped.extractall(install)
    temp = workspace / "temp"
    profile = workspace / "profile"
    for directory in (temp, profile):
        directory.mkdir()
    environment = {key: os.environ[key] for key in ("SystemRoot", "WINDIR", "ComSpec", "SystemDrive")
                   if key in os.environ}
    environment.update({"PATH": str(install / "runtime"), "TEMP": str(temp), "TMP": str(temp),
                        "USERPROFILE": str(profile), "PCB_LAB_DISTRO": "unavailable-qa-distro",
                        "PYTHONDONTWRITEBYTECODE": "1"})
    system = Path(os.environ["SystemRoot"]) / "System32"
    runtime = install / "runtime/python.exe"
    version = subprocess.check_output([runtime, "--version"], env=environment, text=True).strip()
    if version != "Python 3.13.11":
        raise ValueError(f"嵌入运行时版本异常：{version}")
    process = subprocess.Popen([system / "cmd.exe", "/d", "/c", "启动实验台.cmd", "--port", "0"],
                               cwd=install, env=environment, stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
    replies = queue.Queue()
    threading.Thread(target=lambda: replies.put(process.stdout.readline()), daemon=True).start()
    results = []
    try:
        banner = replies.get(timeout=20).decode("utf-8", "replace")
        match = re.search(r"http://127\.0\.0\.1:\d+/", banner)
        if not match:
            raise RuntimeError(f"启动器未报告服务地址：{banner}")
        base = match.group()
        http = build_opener(ProxyHandler({}))

        def api(endpoint, payload=None, method=None):
            req = Request(base + endpoint, method=method,
                          data=json.dumps(payload).encode() if payload is not None else None,
                          headers={"Content-Type": "application/json"})
            with http.open(req, timeout=15) as response:
                return json.load(response)

        with http.open(base, timeout=10) as page:
            if page.status != 200 or b"<html" not in page.read().lower():
                raise AssertionError("工作台入口未返回 HTML")
        cases = json.loads((install / "examples/rtl/scenarios.json").read_text(encoding="utf-8"))
        for design, board in [("logic", "A"), ("logic", "B"), ("switch", "A"), ("counter", "A")]:
            state = api("api/sessions", {"design": design, "board": board})
            endpoint = "api/sessions/" + state["id"]
            try:
                if state["backend"] != "windows-x86_64":
                    raise AssertionError("内置案例未使用随包原生模型")
                for event in cases[design]["events"]:
                    state = api(endpoint + "/step", event)
                frames = {f["tick"]: f["values"] for f in state["history"]}
                for check in cases[design]["assertions"]:
                    if any(frames[check["tick"]][k] != v for k, v in check["values"].items()):
                        raise AssertionError(f"{design} 状态与原场景的断言不符")
                replayed = api(endpoint + "/replay", {"events": state["events"]})
                if replayed["trace_sha256"] != state["trace_sha256"]:
                    raise AssertionError("解压后重播摘要不一致")
                results.append({k: state[k] for k in ("board", "design", "backend", "tick", "trace_sha256")})
            finally:
                api(endpoint, method="DELETE")
    finally:
        if process.poll() is None:
            subprocess.run([system / "taskkill.exe", "/PID", str(process.pid), "/T", "/F"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        process.wait(timeout=10)
        process.stdout.close()
    repacked = workspace / PRODUCT
    subprocess.run([runtime, "-B", "-X", "utf8", str(install / "tools/release.py"),
                    "--output", str(repacked)], cwd=install, env=environment,
                   stdout=subprocess.DEVNULL, check=True, timeout=180)
    verify(repacked)
    original_hash = hashlib.sha256(archive.read_bytes()).hexdigest()
    rebuilt_hash = hashlib.sha256(repacked.read_bytes()).hexdigest()
    with ZipFile(archive) as original, ZipFile(repacked) as rebuilt:
        if original.read("release-manifest.json") != rebuilt.read("release-manifest.json"):
            raise AssertionError("离线重打包文件清单或内容发生变化")
    return {"scope": "同一台 Windows 主机，全新临时目录、配置与 TEMP；非独立 Windows 安装",
            "os": platform.platform(), "runtime": version, "path": "仅发布包 runtime 目录",
            "entry": "启动实验台.cmd --port 0", "verified_files": count, "results": results,
            "release_sha256": original_hash, "repacked_sha256": rebuilt_hash,
            "offline_repack_content_identical": True, "byte_identical_zip": original_hash == rebuilt_hash}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", nargs="?", type=Path, default=ROOT / "release" / PRODUCT)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="pcb-fpga-qa-") as scratch:
        result = smoke(args.archive.resolve(), Path(scratch))
    output = json.dumps(result, ensure_ascii=False, indent=2)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(output + "\n", encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
