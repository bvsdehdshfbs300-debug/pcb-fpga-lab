"""One compiled Verilator model per interactive session."""
from __future__ import annotations

from collections import deque
import hashlib
import queue
import subprocess
import threading
import uuid

from .toolchain import HERE, INPUTS, OUTPUTS, model_program


DESIGNS = {
    "logic": ("按键点灯", "按下 SW1 时 LED_OUT 输出高电平。"),
    "switch": ("拨码异或", "按键与拨码状态相异时 LED_OUT 输出高电平。"),
    "counter": ("消抖计数", "连续四个稳定采样确认一次变化，十进制计数显示在七段管上。"),
}
SIGNALS = {**INPUTS, **OUTPUTS}
DRIVABLE = ("rst_i", "key_i", "sw_i")
WINDOW = 4096
MAX_EVENTS = 32768
MAX_RUN_CYCLES = 1_000_000


def list_designs():
    return [{"id": key, "title": title, "description": description}
            for key, (title, description) in DESIGNS.items()]


def source_for(design):
    if design not in DESIGNS:
        raise ValueError(f"未知设计 {design}")
    return (HERE.parent / "examples" / "rtl" / f"{design}.v").read_text(encoding="utf-8")


def validate_event(inputs, cycles):
    if type(cycles) is not int or not 1 <= cycles <= 256:
        raise ValueError("步数须为 1–256 个完整周期")
    if not isinstance(inputs, dict):
        raise ValueError("inputs 必须为端口和值组成的对象")
    for name, value in inputs.items():
        if name not in DRIVABLE or type(value) not in (int, bool) or value not in (0, 1):
            raise ValueError(f"非法输入 {name}，仅接受 rst_i/key_i/sw_i 的 0 或 1")


def _read_lines(stream, replies):
    try:
        for line in stream:
            replies.put(line.rstrip())
    finally:
        replies.put(None)


class Session:
    def __init__(self, design="logic", rtl=None, board_hash="", bindings_hash=""):
        base = source_for(design)
        self.design = design
        self.source = base if rtl is None else rtl
        self.build_dir, self.argv, self.engine, self.backend = model_program(design, self.source)
        self.rtl_hash = hashlib.sha256(self.source.encode()).hexdigest()
        self.board_hash = board_hash
        self.bindings_hash = bindings_hash
        self.process = None
        self.reset()

    def _reply(self):
        try:
            line = self.replies.get(timeout=8)
            if line is None:
                raise RuntimeError("仿真进程断连，请复位或重播输入记录")
            return line
        except queue.Empty as exc:
            self.close()
            raise RuntimeError("仿真进程超时，请复位或重播输入记录") from exc

    def close(self):
        proc = self.process
        if proc is None:
            return
        self.process = None
        try:
            proc.stdin.close()
        except (OSError, ValueError):
            pass
        try:
            proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=2)
        self.reader.join(timeout=1)
        proc.stdout.close()

    def _frame(self, clock, outputs):
        values = {"clk_i": clock, **self.inputs, **dict(zip(OUTPUTS, outputs))}
        self.digest.update(bytes(values[name] for name in SIGNALS))
        self.history.append({"tick": self.tick, "seq": self.seq, "values": values})
        return self.history[-1]

    def reset(self):
        self.close()
        self.history = deque(maxlen=WINDOW)
        self.events = []
        self.inputs = dict.fromkeys(DRIVABLE, 0)
        self.tick = self.seq = 0
        self.run_id = uuid.uuid4().hex
        self.result_type = "live"
        self.digest = hashlib.sha256()
        self.replies = queue.SimpleQueue()
        self.process = subprocess.Popen(self.argv,
            cwd=self.build_dir, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, text=True, encoding="ascii", bufsize=1,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.reader = threading.Thread(target=_read_lines, args=(self.process.stdout, self.replies), daemon=True)
        self.reader.start()
        try:
            message = self._reply().split()
            if len(message) != 1 + len(OUTPUTS) or message[0] != "READY":
                raise RuntimeError("仿真模型未返回启动状态")
            self._frame(0, list(map(int, message[1:])))
        except Exception:
            self.close()
            raise
        return self.snapshot()

    def step(self, inputs=None, cycles=1):
        inputs = {} if inputs is None else inputs
        validate_event(inputs, cycles)
        if self.seq >= MAX_EVENTS or self.tick // 2 + cycles > MAX_RUN_CYCLES:
            raise ValueError("本次运行已达上限，请保存输入记录并复位")
        if self.process is None:
            raise RuntimeError("会话已关闭，请复位")
        next_inputs = {**self.inputs, **{k: int(v) for k, v in inputs.items()}}
        try:
            line = " ".join(str(next_inputs[name]) for name in DRIVABLE)
            self.process.stdin.write(f"{line} {cycles}\n")
            self.process.stdin.flush()
            outputs = list(map(int, self._reply().split()))
            if len(outputs) != cycles * 2 * len(OUTPUTS):
                raise RuntimeError("仿真数据长度错误，请复位")
        except (OSError, ValueError, RuntimeError) as exc:
            self.close()
            raise RuntimeError(f"仿真会话中断：{exc}") from exc
        self.inputs = next_inputs
        self.seq += 1
        self.result_type = "live"
        self.events.append({"seq": self.seq, "tick": self.tick + 1, "inputs": dict(inputs), "cycles": cycles})
        for offset in range(0, len(outputs), len(OUTPUTS)):
            self.tick += 1
            self._frame(int(self.tick % 2 == 0), outputs[offset:offset + len(OUTPUTS)])
        return self.history[-1]

    def replay(self, events):
        if not isinstance(events, list) or len(events) > MAX_EVENTS:
            raise ValueError("事件列表无效或过长")
        next_tick = 1
        for index, event in enumerate(events, 1):
            if not isinstance(event, dict) or "inputs" not in event or "cycles" not in event:
                raise ValueError("事件缺少 inputs 或 cycles")
            validate_event(event["inputs"], event["cycles"])
            if event.get("tick", next_tick) != next_tick or event.get("seq", index) != index:
                raise ValueError("事件时刻或序号不连续")
            next_tick += event["cycles"] * 2
        if next_tick > 2 * MAX_RUN_CYCLES + 1:
            raise ValueError("运行周期超出上限")
        self.reset()
        for event in events:
            self.step(event["inputs"], event["cycles"])
        self.result_type = "replay"
        return self.snapshot()

    def record(self):
        return {"format_version": 1, "run_id": self.run_id, "design": self.design,
                "board_hash": self.board_hash, "bindings_hash": self.bindings_hash,
                "rtl_hash": self.rtl_hash, "engine": self.engine, "backend": self.backend, "seed": 0,
                "time_unit": "1ns", "period_ticks": 2, "tick": self.tick,
                "result_type": self.result_type, "trace_sha256": self.digest.hexdigest(),
                "events": list(self.events)}

    def snapshot(self):
        return {**self.record(), "seq": self.seq, "values": dict(self.history[-1]["values"]),
                "history": list(self.history), "history_start": self.history[0]["tick"],
                "encoding": "two-state", "signal_widths": SIGNALS}

    def vcd(self):
        ids = {name: chr(33 + idx) for idx, name in enumerate(SIGNALS)}
        lines = ["$version PCB FPGA Lab Verilator sampled trace $end",
                 "$timescale 1ns $end", "$scope module top $end"]
        lines.extend(f"$var wire {width} {ids[name]} {name} $end" for name, width in SIGNALS.items())
        lines.extend(["$upscope $end", "$enddefinitions $end"])
        previous = {}
        for frame in self.history:
            lines.append(f"#{frame['tick']}")
            for name, val in frame["values"].items():
                if previous.get(name) == val:
                    continue
                if SIGNALS[name] == 1:
                    lines.append(f"{val}{ids[name]}")
                else:
                    lines.append(f"b{val:0{SIGNALS[name]}b} {ids[name]}")
            previous = frame["values"]
        return "\n".join(lines) + "\n"
