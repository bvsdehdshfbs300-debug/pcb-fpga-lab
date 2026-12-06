"""Rebuild the bundled 64-bit Windows executables on Ubuntu 24.04.

Run inside Ubuntu (or WSL Ubuntu): python3 -m sim.build_windows
Requires verilator, g++-mingw-w64-x86-64-posix and binutils-mingw-w64-x86-64.
"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from .session import DESIGNS, source_for
from .toolchain import HERE, check_ports, runner_bytes

COMPILER = "x86_64-w64-mingw32-g++-posix"
HEADERS = Path("/usr/share/verilator/include")


def compile_models(output):
    env = {**os.environ, "LC_ALL": "C", "SOURCE_DATE_EPOCH": "0"}
    compiler = subprocess.check_output([COMPILER, "--version"], text=True).splitlines()[0]
    engine = subprocess.check_output(["verilator", "--version"], text=True).strip()
    runner = runner_bytes()
    manifest = {"platform": "windows-x86_64", "engine": engine, "compiler": compiler,
                "runner_sha256": hashlib.sha256(runner).hexdigest(), "models": {}}
    output.mkdir(parents=True, exist_ok=True)
    flags = ["-std=gnu++17", "-Os", "-DNDEBUG", "-ffunction-sections", "-fdata-sections",
             "-frandom-seed=pcb-fpga-lab", "-I" + str(HEADERS), "-I" + str(HEADERS / "vltstd"), "-Iobj_dir"]
    with tempfile.TemporaryDirectory() as scratch:
        work = Path(scratch)
        def run(*args):
            subprocess.run(args, cwd=work, env=env, check=True)

        for name in ("verilated", "verilated_threads"):
            run(COMPILER, *flags, "-c", str(HEADERS / (name + ".cpp")), "-o", name + ".o")
        for design in DESIGNS:
            source = source_for(design).encode()
            (work / "top.v").write_bytes(source)
            (work / "runner.cpp").write_bytes(runner)
            run("verilator", "--xml-only", "--xml-output", "ports.xml", "--top-module", "top", "top.v")
            check_ports(work)
            run("verilator", "--cc", "--top-module", "top", "top.v")
            parts = [str(file.relative_to(work)) for file in sorted((work / "obj_dir").glob("*.cpp"))]
            run(COMPILER, *flags, "runner.cpp", *parts, "verilated.o", "verilated_threads.o",
                "-static", "-s", "-Wl,--gc-sections,--no-insert-timestamp", "-o", "model.exe")
            target = output / (design + ".exe")
            shutil.copy2(work / "model.exe", target)
            manifest["models"][design] = {"rtl_sha256": hashlib.sha256(source).hexdigest(),
                                          "exe_sha256": hashlib.sha256(target.read_bytes()).hexdigest()}
            shutil.rmtree(work / "obj_dir")
    (output / "manifest.json").write_bytes((json.dumps(manifest, indent=2) + "\n").encode())


if __name__ == "__main__":
    compile_models(HERE / "bin" / "windows-x86_64")
