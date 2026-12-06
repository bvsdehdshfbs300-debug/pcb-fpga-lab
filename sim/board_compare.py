"""Run the selected laboratory stimulus independently against both board revisions."""
from contextlib import ExitStack
import json
from pathlib import Path

from sim.session import Session

SCENARIOS = Path(__file__).resolve().parents[1] / "examples/rtl/scenarios.json"


def led_map(package):
    mapping = {}
    for component in package["board"]["components"]:
        if component["kind"] == "led":
            matches = [s for s in component["signals"] if s["role"] == "value"]
            if len(matches) == 1:
                mapping[component["ref"]] = matches[0]
    return mapping


def leds(values, mapping):
    return {ref: ((values[s["port"]] >> s["bit"]) & 1) ^ int(s.get("activeLow", False))
            for ref, s in mapping.items()}


def compare(design, boards):
    scenarios = json.loads(SCENARIOS.read_text(encoding="utf-8"))
    if design not in scenarios:
        raise ValueError("未知的对照案例")
    scenario = scenarios[design]
    samples, maps, paths, runs, positions = {}, {}, {}, {}, {}
    with ExitStack() as stack:
        for revision, (package, board_hash) in boards.items():
            mapping = led_map(package)
            if not {"D1", "D2"}.issubset(mapping):
                raise ValueError("本次改线对照需要已绑定的 D1 和 D2")
            maps[revision] = mapping
            paths[revision] = {
                ref: " → ".join([f"{ref}.{s['pin']}", s["net"], *s["via"],
                                *([s["boundNet"]] if s["net"] != s["boundNet"] else []), s["port"]])
                for ref, s in mapping.items()
            }
            positions[revision] = sorted((c["ref"], c["x"], c["y"], c["rotation"], c["side"])
                                         for c in package["board"]["components"])
            engine = Session(design=design, board_hash=board_hash,
                             bindings_hash=package["manifest"]["assets"]["bindings.json"])
            stack.callback(engine.close)
            samples[revision] = [engine.snapshot()["history"][-1]]
            for event in scenario["events"]:
                samples[revision].append(engine.step(event["inputs"], event["cycles"]))
            runs[revision] = engine.record()
    a, b = runs["A"], runs["B"]
    rows = []
    for left, right in zip(samples["A"], samples["B"], strict=True):
        values = left["values"]
        rows.append({"tick": left["tick"], "inputs": {s: values[s] for s in ("key_i", "sw_i", "rst_i")},
                     "values": values, "boards": {"A": leds(values, maps["A"]),
                                                  "B": leds(right["values"], maps["B"])}})
    swapped = all(r["boards"]["A"]["D1"] == r["boards"]["B"]["D2"] and
                  r["boards"]["A"]["D2"] == r["boards"]["B"]["D1"] for r in rows)
    checks = {"same_rtl": a["rtl_hash"] == b["rtl_hash"], "same_bindings": a["bindings_hash"] == b["bindings_hash"],
              "same_inputs": a["events"] == b["events"], "same_geometry": positions["A"] == positions["B"],
              "same_trace": a["trace_sha256"] == b["trace_sha256"],
              "swapped_leds": swapped and any(r["boards"]["A"]["D1"] != r["boards"]["A"]["D2"] for r in rows)}
    return {"design": design, "title": scenario["title"], "rtl_hash": a["rtl_hash"],
            "bindings_hash": a["bindings_hash"], "rows": rows, "checks": checks, "paths": paths,
            "runs": runs, "sources": {r: p["manifest"]["source"] for r,(p,_) in boards.items()}}
