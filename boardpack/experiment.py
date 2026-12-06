"""Portable replay archive. Reading an experiment validates data without invoking a compiler."""
import io
import zipfile
import zlib

from . import BoardError, as_json, asset_bytes, digest, json_bytes, load_package, rebind

FORMAT = "pcb-fpga-lab.experiment"
PAYLOADS = {"board.board.zip", "top.v", "bindings.json", "run.json", "wave.vcd"}
MAX_SIZE = 48 * 1024 * 1024


def _validate(board, rtl, bindings, record):
    if not isinstance(record, dict) or not isinstance(record.get("events"), list):
        raise BoardError("run.json：缺少运行记录或输入事件列表")
    if record.get("format_version") != 1:
        raise BoardError("run.json：不支持的运行记录版本")
    if not isinstance(bindings, dict):
        raise BoardError("bindings.json：端口绑定必须为 JSON 对象")
    for key, data in (("board_hash", board), ("rtl_hash", rtl)):
        if record.get(key) != digest(data):
            raise BoardError(f"run.json：{key} 与存档文件的 SHA-256 不一致")
    pkg = load_package(board)
    if bindings == pkg["bindings"]:
        binding_bytes = asset_bytes(board, "bindings.json")
    else:
        rebind(pkg, bindings)
        binding_bytes = json_bytes(bindings)
    if record.get("bindings_hash") != digest(binding_bytes):
        raise BoardError("run.json：bindings_hash 与确认过的绑定不一致")
    return binding_bytes


def pack_experiment(board_bytes, rtl_text, effective_bindings, run_record, vcd_text):
    if not isinstance(board_bytes, bytes):
        raise BoardError("board.board.zip：需要原始板卡 ZIP 字节")
    if not isinstance(rtl_text, str) or not isinstance(vcd_text, str):
        raise BoardError("top.v 与 wave.vcd 必须为文本")
    rtl = rtl_text.encode("utf-8")
    binding = _validate(board_bytes, rtl, effective_bindings, run_record)
    files = {"board.board.zip": board_bytes, "bindings.json": binding, "top.v": rtl,
             "run.json": json_bytes(run_record), "wave.vcd": vcd_text.encode("utf-8")}
    manifest = {"format": FORMAT, "formatVersion": 1, "assets": {k: digest(v) for k, v in files.items()}}
    files["manifest.json"] = json_bytes(manifest)
    if sum(map(len, files.values())) > MAX_SIZE:
        raise BoardError("实验存档解包后超过 48 MiB")
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        for name, data in sorted(files.items()):
            info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            archive.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)
    return out.getvalue()


def unpack_experiment(zip_bytes):
    if not isinstance(zip_bytes, bytes) or len(zip_bytes) > MAX_SIZE + 1024 * 1024:
        raise BoardError("实验存档须为大小在限制内的 ZIP 文件")
    try:
        with zipfile.ZipFile(io.BytesIO(zip_bytes)) as archive:
            entries = archive.infolist()
            expected = PAYLOADS | {"manifest.json"}
            if len(entries) != len(expected) or {f.filename for f in entries} != expected:
                raise BoardError("实验存档缺少必需文件，或含重复、未知路径")
            if sum(f.file_size for f in entries) > MAX_SIZE:
                raise BoardError("实验存档解包后超过 48 MiB")
            files = {f.filename: archive.read(f) for f in entries}
    except (zipfile.BadZipFile, OSError, RuntimeError, NotImplementedError, zlib.error, EOFError) as exc:
        raise BoardError(f"实验 ZIP 损坏或压缩方式无法读取：{exc}") from exc
    manifest = as_json(files.pop("manifest.json"), "manifest.json")
    if not isinstance(manifest, dict) or manifest.get("format") != FORMAT or manifest.get("formatVersion") != 1:
        raise BoardError("manifest.json：不支持的实验存档格式或版本")
    hashes = manifest.get("assets")
    if not isinstance(hashes, dict) or hashes.keys() != PAYLOADS:
        raise BoardError("manifest.json：实验资源清单不完整")
    for name, data in files.items():
        if digest(data) != hashes[name]:
            raise BoardError(f"{name}：实验存档 SHA-256 校验失败")
    record = as_json(files["run.json"], "run.json")
    bindings = as_json(files["bindings.json"], "bindings.json")
    board = files["board.board.zip"]
    _validate(board, files["top.v"], bindings, record)
    try:
        rtl = files["top.v"].decode("utf-8")
        files["wave.vcd"].decode("utf-8")
    except UnicodeError as exc:
        raise BoardError("top.v 或 wave.vcd 含无效 UTF-8 文本") from exc
    return dict(board=board, rtl=rtl, bindings=bindings, record=record)
