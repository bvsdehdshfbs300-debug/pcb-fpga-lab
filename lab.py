"""Loopback workbench. Each browser tab owns a persistent RTL model."""
from __future__ import annotations

import argparse
import contextlib
import hashlib
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import sys
import threading
import time
from urllib.parse import urlsplit
import webbrowser

from boardpack import asset_bytes, load_package, rebind
from boardpack.parsers import decode
from sim.board_compare import compare
from sim.session import Session, list_designs
from sim.toolchain import INPUTS, OUTPUTS

ROOT = Path(__file__).resolve().parent
WEB = ROOT / "web"
BUILTINS = {rev: ROOT / "examples" / "boards" / f"{rev}.board.zip" for rev in ("A", "B")}
MAX_UPLOAD = 24 * 1024 * 1024
IDLE_SECONDS = 30 * 60


class HttpError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def sha(data):
    return hashlib.sha256(data).hexdigest()


def json_bytes(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode()


class Lab:
    def __init__(self):
        self.lock = threading.RLock()
        self.boards = {}
        self.sessions = {}
        self.build_slot = threading.BoundedSemaphore(2)
        self.opening = 0

    def board_bytes(self, key):
        if key in BUILTINS:
            return BUILTINS[key].read_bytes()
        with self.lock:
            if key not in self.boards:
                raise HttpError(404, "板卡不存在，请重新导入板卡包")
            return self.boards[key]

    def describe(self, key, bindings=None):
        board = load_package(self.board_bytes(key), bindings=bindings)
        return dict(board, id=key, modelUrl=f"/api/boards/{key}/model.glb")

    def import_board(self, data):
        package = load_package(data)
        key = sha(data)
        with self.lock:
            if key not in self.boards and (len(self.boards) >= 16 or
                    sum(map(len, self.boards.values())) + len(data) > 96 * 1024**2):
                raise HttpError(409, "已到本地导入缓存上限，重启实验台可清空缓存")
            self.boards[key] = data
        return dict(package, id=key, modelUrl=f"/api/boards/{key}/model.glb")

    def create(self, request):
        key = request.get("board", "A")
        data = self.board_bytes(key)
        original = load_package(data)
        edited = request.get("bindings")
        package = original if edited is None or edited == original["bindings"] else rebind(original, edited)
        for port, spec in package["bindings"]["ports"].items():
            expected = INPUTS if spec["direction"] == "input" else OUTPUTS
            if port not in expected or expected[port] != spec["width"]:
                raise ValueError(f"bindings.json：{port} 的名称、方向或位宽与本地 top 模块不匹配")
        design = request.get("design", "logic")
        if design not in {d["id"] for d in list_designs()}:
            raise ValueError("未知的 RTL 案例")
        source = request.get("rtl")
        if source is not None and not isinstance(source, str):
            raise ValueError("RTL 必须为单文件文本")
        binding_hash = (sha(json_bytes(package["bindings"])) if package is not original
                        else package["manifest"]["assets"]["bindings.json"])
        if not self.build_slot.acquire(blocking=False):
            raise HttpError(429, "正在编译其他案例，请稍后重试")
        handle = secrets.token_hex(16)
        try:
            with self.lock:
                if len(self.sessions) + self.opening >= 12:
                    raise HttpError(429, "会话已满，关闭空闲实验后重试")
                self.opening += 1
            try:
                model = Session(design=design, rtl=source, board_hash=sha(data), bindings_hash=binding_hash)
                with self.lock:
                    self.sessions[handle] = [model, threading.RLock(), time.monotonic(), key, package["bindings"]]
                return self.snapshot(handle, model, key)
            finally:
                with self.lock:
                    self.opening -= 1
        finally:
            self.build_slot.release()

    @staticmethod
    def snapshot(handle, model, board):
        return dict(model.snapshot(), id=handle, board=board)

    @contextlib.contextmanager
    def session(self, handle):
        with self.lock:
            entry = self.sessions.get(handle)
            if not entry:
                raise HttpError(404, "本地会话已结束，请重新运行")
            entry[1].acquire()
            entry[2] = time.monotonic()
        try:
            yield entry[0], entry[3], entry[4]
        finally:
            entry[2] = time.monotonic()
            entry[1].release()

    def drop(self, handle, expired=False):
        with self.lock:
            entry = self.sessions.get(handle)
            if not entry:
                return
            if expired and (time.monotonic() - entry[2] <= IDLE_SECONDS or
                            not entry[1].acquire(blocking=False)):
                return
            self.sessions.pop(handle)
            if expired:
                entry[1].release()
        with entry[1]:
            entry[0].close()


class Server(ThreadingHTTPServer):
    daemon_threads = True
    def service_actions(self):
        with self.lab.lock:
            handles = list(self.lab.sessions)
        for handle in handles:
            self.lab.drop(handle, expired=True)


class Handler(BaseHTTPRequestHandler):
    server_version = "PcbFpgaLab/1"
    def log_message(self, *args):
        pass

    def send(self, content, mime="application/json", status=200, filename=None):
        if not isinstance(content, bytes):
            content = json_bytes(content)
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(content)

    def body(self, binary=False):
        size = int(self.headers.get("Content-Length", 0))
        if size < 0 or size > (MAX_UPLOAD if binary else 2 * 1024**2):
            raise HttpError(413, "提交的数据过大")
        data = self.rfile.read(size)
        if binary:
            return data
        if self.headers.get_content_type() != "application/json":
            raise HttpError(415, "需要 application/json 格式")
        value = json.loads(data)
        if not isinstance(value, dict):
            raise ValueError("请求必须是 JSON 对象")
        return value

    def dispatch(self):
        port = self.server.server_port
        hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        if self.headers.get("Host") not in hosts:
            raise HttpError(403, "仅支持本机访问")
        origin = self.headers.get("Origin")
        if self.command != "GET" and ((origin and origin != "http://" + self.headers["Host"])
                                      or self.headers.get("Sec-Fetch-Site") == "cross-site"):
            raise HttpError(403, "仅接受当前实验台发起的请求")
        path = urlsplit(self.path).path.strip("/")
        parts = path.split("/")
        method, lab = self.command, self.server.lab
        if path == "api/experiments/preview" and method == "POST":
            from boardpack.experiment import unpack_experiment
            saved = unpack_experiment(self.body(binary=True))
            board_data = saved["board"]
            original_key = next((k for k in BUILTINS if lab.board_bytes(k) == board_data), None)
            key = original_key or lab.import_board(board_data)["id"]
            return self.send({"board": lab.describe(key, saved["bindings"]), "rtl": saved["rtl"],
                              "record": saved["record"]})
        if path == "api/compare" and method == "POST":
            request = self.body()
            if not lab.build_slot.acquire(blocking=False):
                raise HttpError(429, "其他实验正在准备模型，请稍后重试")
            try:
                boards = {}
                for revision in BUILTINS:
                    data = lab.board_bytes(revision)
                    boards[revision] = (load_package(data), sha(data))
                return self.send(compare(request.get("design", "logic"), boards))
            finally:
                lab.build_slot.release()
        if path == "api/catalog" and method == "GET":
            return self.send({"boards": [{"id": r, "label": f"教学板 {r}", "revision": r} for r in BUILTINS],
                              "designs": [dict(d, label=d["title"]) for d in list_designs()],
                              "defaultBoard": "A", "defaultDesign": "logic"})
        if parts[:2] == ["api", "designs"] and len(parts) == 4 and parts[3] == "rtl" and method == "GET":
            if parts[2] in {d["id"] for d in list_designs()}:
                return self.send((ROOT / "examples" / "rtl" / (parts[2] + ".v")).read_bytes(),
                                 "text/plain; charset=utf-8")
        if parts[:2] == ["api", "boards"]:
            if len(parts) == 5 and parts[3] == "sources" and method == "GET":
                asset = {"netlist": "raw/netlist.net", "placements": "raw/placements.csv"}.get(parts[4])
                if not asset:
                    raise HttpError(404, "未知工程原件")
                content = asset_bytes(lab.board_bytes(parts[2]), asset)
                return self.send(decode(content, asset).encode(), "text/plain; charset=utf-8")
            if len(parts) == 2 and method == "POST":
                return self.send(lab.import_board(self.body(binary=True)), status=201)
            if len(parts) == 3 and method == "GET":
                return self.send(lab.describe(parts[2]))
            if len(parts) == 4:
                key, action = parts[2:]
                if action == "bindings" and method == "POST":
                    bindings = self.body().get("bindings")
                    if not isinstance(bindings, dict):
                        raise ValueError("缺少端口绑定对象")
                    return self.send(lab.describe(key, bindings))
                if action == "model.glb" and method == "GET":
                    return self.send(asset_bytes(lab.board_bytes(key), "board.glb"), "model/gltf-binary")
                if action == "package" and method == "GET":
                    return self.send(lab.board_bytes(key), "application/zip", filename=f"{key}.board.zip")
        if parts[:2] == ["api", "sessions"]:
            if len(parts) == 2 and method == "POST":
                return self.send(lab.create(self.body()), status=201)
            if len(parts) == 3 and method == "DELETE":
                lab.drop(parts[2])
                return self.send({"closed": True})
            if len(parts) in (3, 4):
                handle = parts[2]
                action = parts[3] if len(parts) == 4 else ""
                with lab.session(handle) as (model, board, bindings):
                    if method == "POST":
                        req = self.body()
                        if action == "step":
                            model.step(req.get("inputs", {}), req.get("cycles", 1))
                        elif action == "reset":
                            model.reset()
                        elif action == "replay":
                            model.replay(req.get("events"))
                        else:
                            raise HttpError(404, "未知运行操作")
                    elif method == "GET" and action == "record":
                        return self.send(dict(model.record(), board=board), filename="run.json")
                    elif method == "GET" and action == "vcd":
                        return self.send(model.vcd().encode(), "text/plain", filename="wave.vcd")
                    elif method == "GET" and action == "archive":
                        from boardpack.experiment import pack_experiment
                        data = pack_experiment(lab.board_bytes(board), model.source, bindings,
                                               model.record(), model.vcd())
                        return self.send(data, "application/zip", filename=f"{model.design}-{model.run_id[:8]}.fpga-lab.zip")
                    elif method != "GET" or action:
                        raise HttpError(404, "未知运行操作")
                    return self.send(lab.snapshot(handle, model, board))
        if method == "GET" and parts[0] != "api":
            name = (WEB / (path or "index.html")).resolve()
            if WEB in name.parents and name.is_file():
                mime = {".js": "text/javascript", ".mjs": "text/javascript", ".css": "text/css",
                        ".html": "text/html", ".woff2": "font/woff2", ".png": "image/png",
                        ".svg": "image/svg+xml", ".ico": "image/x-icon"}.get(name.suffix, "application/octet-stream")
                return self.send(name.read_bytes(), mime)
        raise HttpError(404, "找不到该资源")

    def handle_request(self):
        try:
            self.dispatch()
        except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
            return
        except Exception as exc:
            if isinstance(exc, HttpError):
                status = exc.status
            elif isinstance(exc, (ValueError, TypeError, KeyError, UnicodeError)):
                status = HTTPStatus.BAD_REQUEST
            else:
                status = HTTPStatus.INTERNAL_SERVER_ERROR
                print(f"本地服务错误 {type(exc).__name__}: {exc}", file=sys.stderr)
            try:
                self.send({"error": str(exc)[:3500]}, status=status)
            except OSError:
                pass

    do_GET = do_POST = do_DELETE = handle_request


def main():
    parser = argparse.ArgumentParser(description="画完就跑 · 本地 PCB / FPGA 实验台")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--open", action="store_true", help="启动后在浏览器打开")
    args = parser.parse_args()
    with Server(("127.0.0.1", args.port), Handler) as server:
        server.lab = Lab()
        url = f"http://127.0.0.1:{server.server_port}/"
        print(f"画完就跑  {url}", flush=True)
        if args.open:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            for handle in list(server.lab.sessions):
                server.lab.drop(handle)


if __name__ == "__main__":
    main()
