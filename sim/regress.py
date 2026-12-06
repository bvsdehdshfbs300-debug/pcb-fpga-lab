"""Compare native Verilator sessions to independently clocked Icarus testbenches.

    python -m sim.regress --out out/regression
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .session import DESIGNS, SIGNALS, Session, source_for, validate_event
from .toolchain import HERE, INPUTS, run


def scenarios():
    return json.loads((HERE.parent / "examples/rtl/scenarios.json").read_text(encoding="utf-8"))


def make_testbench(events):
    # Physical time 0..2 ns establishes reset; logical tick 0 is physical 2 ns.
    declarations = []
    for name, width in SIGNALS.items():
        kind = "reg" if name in INPUTS else "wire"
        size = f"[{width-1}:0] " if width > 1 else ""
        declarations.append(f"{kind} {size}{name};")
    ports = ", ".join(f".{name}({name})" for name in SIGNALS)
    strobe = '$strobe("S %0d ' + " ".join("%b" for _ in SIGNALS) + '", tick, ' + ", ".join(SIGNALS) + ");"
    lines = ["`timescale 1ns/1ns", "module tb;", *declarations, f"top dut({ports});",
             "integer tick;", "initial begin", "tick=0; clk_i=0; rst_i=1; key_i=0; sw_i=0;",
             "#1 clk_i=1;", '#1 clk_i=0; rst_i=0; $dumpfile("golden.vcd"); $dumpvars(0,dut);', strobe]
    for event in events:
        validate_event(event["inputs"], event["cycles"])
        assignments = " ".join(f"{k}=1'b{int(v)};" for k, v in event["inputs"].items())
        lines.extend([f"repeat ({event['cycles']}) begin", f"#1 clk_i=0; {assignments} tick=tick+1;",
                      strobe, "#1 clk_i=1; tick=tick+1;", strobe, "end"])
    return "\n".join([*lines, "#1 $finish;", "end", "endmodule", ""])


def icarus(design, events, directory):
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "top.v").write_bytes(source_for(design).encode())
    (directory / "tb.v").write_bytes(make_testbench(events).encode())
    run(directory, "iverilog", "-g2012", "-s", "tb", "-o", "baseline.vvp", "tb.v", "top.v")
    stdout = run(directory, "vvp", "baseline.vvp")
    (directory / "baseline.vvp").unlink()
    frames = {}
    for line in stdout.splitlines():
        if not line.startswith("S "):
            continue
        _, tick, *bits = line.split()
        frames[int(tick)] = {name: (value if ("x" in value or "z" in value) else int(value, 2))
                             for name, value in zip(SIGNALS, bits, strict=True)}
    return frames


def write_json(file, value):
    file.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def check_assertions(design, scenario, frames):
    for assertion in scenario["assertions"]:
        values = frames[assertion["tick"]]
        for name, expected in assertion["values"].items():
            if values[name] != expected:
                raise AssertionError(f"{design} tick {assertion['tick']} {name}: {values[name]} != {expected}")


def batch(design, scenario, directory):
    frames = icarus(design, scenario["events"], directory)
    check_assertions(design, scenario, frames)
    write_json(directory / "scenario.json", scenario)
    write_json(directory / "sampled.json", {"result_type": "batch", "time_unit": "1ns",
               "encoding": "four-state", "frames": [{"tick": tick, "values": values}
                                                    for tick, values in frames.items()]})
    return {"design": design, "frames": len(frames), "assertions": len(scenario["assertions"])}


def compare(design, scenario, directory):
    events = scenario["events"]
    golden = icarus(design, events, directory)
    session = Session(design)
    try:
        for event in events:
            session.step(event["inputs"], event["cycles"])
        frames = {frame["tick"]: frame["values"] for frame in session.history}
        if golden.keys() != frames.keys():
            raise AssertionError(f"{design}: 采样时刻不一致")
        for tick, actual in frames.items():
            if actual != golden[tick]:
                raise AssertionError(f"{design} tick {tick}: {actual} != {golden[tick]}")
        check_assertions(design, scenario, frames)
        record = session.record()
        write_json(directory / "run.json", record)
        write_json(directory / "scenario.json", scenario)
        (directory / "interactive.vcd").write_text(session.vcd(), encoding="ascii")
        session.replay(record["events"])
        if session.record()["trace_sha256"] != record["trace_sha256"]:
            raise AssertionError(f"{design}: 回放轨迹不一致")
        return {"design": design, "engine": record["engine"], "frames": len(frames),
                "signals": list(SIGNALS), "assertions": len(scenario["assertions"]),
                "trace_sha256": record["trace_sha256"], "rtl_hash": record["rtl_hash"],
                "replay_identical": True}
    finally:
        session.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("out/regression"))
    parser.add_argument("--design", choices=list(DESIGNS))
    parser.add_argument("--batch-only", action="store_true", help="仅用 Icarus 批量运行并导出四态快照与 VCD")
    opts = parser.parse_args()
    opts.out.mkdir(parents=True, exist_ok=True)
    execute = batch if opts.batch_only else compare
    results = [execute(key, scenario, opts.out / key) for key, scenario in scenarios().items()
               if opts.design in (None, key)]
    report = {"icarus": run(opts.out, "iverilog", "-V").splitlines()[0],
              "mode": "batch" if opts.batch_only else "cross-check",
              "golden_vcd_tick_zero_ns": 2, "results": results}
    write_json(opts.out / "report.json", report)
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
