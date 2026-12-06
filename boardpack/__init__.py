"""Board package v1. Electrical signals follow netlist pins and explicitly named series resistors."""
import hashlib
import io
import json
import math
from collections import defaultdict
from pathlib import Path, PurePosixPath
import re
import tempfile
import zipfile

from .model import json_bytes, obj_to_glb, unpack_glb, with_authored_components
from .parsers import BoardError, calibrate, finite, pads, placements

MAX_TOTAL = 48 * 1024 * 1024
KINDS = {"fpga","button","dip","led","sevenseg","resistor","fiducial","passive","connector"}
DIRECTIONS = {"button":"input", "dip":"input","led":"output","sevenseg":"output"}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def as_json(data, name):
    def unique(pairs):
        result = {}
        for k, value in pairs:
            if k in result:
                raise BoardError(f"{name}：重复键 {k}")
            result[k] = value
        return result
    try:
        return json.loads(data.decode("utf-8-sig"), object_pairs_hook=unique)
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise BoardError(f"{name}：JSON 格式错误 {exc}") from exc


def _derive(raw, bindings):
    source = as_json(raw["source.json"],"source.json")
    points = placements(raw["placements.csv"],source.get("placementUnit","mm"))
    nets, endpoints = pads(raw["netlist.net"])
    width, height = [finite(source[k],k) for k in ("width","height")]
    if min(width,height)<=0:
        raise BoardError("source.json：板宽与板高必须为正")
    calibration, transform = calibrate(points,source["fiducials"])
    roles = bindings["components"]
    port_at, pins_at_ref = {}, defaultdict(dict)
    for endpoint,(net, line) in endpoints.items():
        ref,pin = endpoint.rsplit(".",1)
        pins_at_ref[ref][pin] = net
    for port,spec in bindings["ports"].items():
        if not re.fullmatch(r"[A-Za-z_][a-zA-Z0-9_$]*",port):
            raise BoardError(f"bindings.json：端口名无效 {port}")
        if spec["direction"] not in {"input","output"} or type(spec["width"]) is not int or not 1<=spec["width"]<=64 or not isinstance(spec["nets"], list) or spec["width"] != len(spec["nets"]):
            raise BoardError(f"bindings.json：{port} 端口方向、位宽或网络数量有误")
        for bit, net in enumerate(spec["nets"]):
            if net not in nets:
                raise BoardError(f"netlist.net：找不到 bindings.json 中 {port} 的 {net}")
            if net in port_at:
                raise BoardError(f"bindings.json：网络 {net} 同时属于多个 RTL 端口/位")
            port_at[net] = (port,bit,spec["direction"])
    series = defaultdict(list)
    for ref,spec in roles.items():
        if ref not in points:
            raise BoardError(f"placements.csv：找不到 bindings.json 配置的 {ref}")
        if spec["kind"] not in KINDS:
            raise BoardError(f"bindings.json：{ref} 未知器件类型")
        if "seriesPins" in spec:
            pair = spec["seriesPins"]
            if spec["kind"] != "resistor" or not isinstance(pair,list) or len(pair)!=2 or set(pair)!=set(pins_at_ref[ref]):
                raise BoardError(f"bindings.json：{ref} 串联电阻须指定两个真实引脚")
            left,right = [pins_at_ref[ref][p] for p in pair]
            if left==right:
                raise BoardError(f"netlist.net：{ref} 两端为同一网络")
            series[left].append((right,ref))
            series[right].append((left,ref))
    notes, comps, drivers = [], [], defaultdict(list)
    model_refs = set(source.get("modelRefs",[]))
    authored_refs=set(source.get("appearance",{}).get("refs",[]))
    for ref, point in points.items():
        spec = roles.get(ref,dict(kind="passive"))
        kind, pins = spec["kind"], pins_at_ref[ref]
        x,y = transform(point["rawX"],point["rawY"])
        if x<-.25 or y<-.25 or x>width+.25 or y>height+.25:
            raise BoardError(f"placements.csv:{point['placementLine']}：校准后 {ref} 不在板框内")
        signals = []
        controls = spec.get("signalPins",{})
        if kind in DIRECTIONS and not controls:
            notes.append(f"{ref}：未配置功能引脚")
        for pin, role in controls.items():
            if pin not in pins:
                raise BoardError(f"netlist.net：{ref}.{pin} 缺少网络")
            if not isinstance(role,dict) or type(role.get("activeLow",False)) is not bool:
                raise BoardError(f"bindings.json：{ref}.{pin} 的有效电平无效")
            net = pins[pin]
            matches = [(net,[])] if net in port_at else []
            # A single, explicitly designated series connection only.
            for adjacent,r in series.get(net,[]):
                if adjacent in port_at:
                    matches.append((adjacent,[r]))
            if len(matches)>1:
                raise BoardError(f"netlist.net：{ref}.{pin} 经 {net} 存在多个候选驱动或歧义")
            if not matches:
                if role.get("optional",False):
                    notes.append(f"{ref}.{pin}（{net}）：未绑定")
                    continue
                raise BoardError(f"bindings.json：{ref}.{pin}（{net}）无法追溯到 RTL 端口")
            path_net,via = matches[0]
            port,bit,direction = port_at[path_net]
            if DIRECTIONS.get(kind,direction)!=direction:
                raise BoardError(f"bindings.json：{ref}.{pin} 与 {port} 方向冲突")
            if kind in {"dip","button"}:
                drivers[(port,bit)].append(ref)
            signals.append(dict(pin=pin,net=net,boundNet=path_net,port=port,bit=bit,activeLow=role.get("activeLow",False),
                                role=role.get("role","value"),via=via,netlistLine=endpoints[ref+"."+pin][1]))
        if ref not in model_refs and ref not in authored_refs:
            notes.append(f"{ref}：缺少外观模型或未确认模型")
        angle = math.radians(point["rotation"])
        (m,k,_), (h,j,_) = calibration["matrix"]
        rot = math.degrees(math.atan2(h*math.cos(angle)+j*math.sin(angle), m*math.cos(angle)+k*math.sin(angle))) % 360
        pose = dict(point, rotation=round(rot,6), rawRotation=point["rotation"])
        comps.append(dict(ref=ref,kind=kind,x=x,y=y,pins=pins,signals=signals,modelPresent=ref in model_refs or ref in authored_refs,edaModelPresent=ref in model_refs,
                          modelSource=("原创器件模型" if ref in authored_refs else "板包模型" if ref in model_refs else "缺少外观模型"),**pose))
    for key,refs in drivers.items():
        if len(refs)>1:
            raise BoardError(f"bindings.json：{key[0]}[{key[1]}] 由多个输入器件驱动 {refs}")
    if calibration["mirrored"]:
        notes.append("基准点确认坐标系镜像，已应用整板变换")
    return dict(width=width,height=height,components=comps,calibration=calibration,diagnostics=notes,nets=nets)


def derive(raw, bindings):
    try:
        return _derive(raw,bindings)
    except BoardError:
        raise
    except (KeyError, TypeError, ValueError, AttributeError, IndexError) as exc:
        raise BoardError(f"板卡字段缺失或类型无效：{exc}") from exc


def _assemble(raw):
    for name in ("source.json","placements.csv","netlist.net","bindings.json"):
        if name not in raw:
            raise BoardError(f"缺少资源 {name}")
    src = as_json(raw["source.json"],"source.json")
    for key in ("boardId","revision","source","exporterVersion","batchId"):
        if not isinstance(src.get(key),str) or not src[key].strip():
            raise BoardError(f"source.json：缺少 {key}")
    files = {"raw/"+k:v for k,v in raw.items() if k!="bindings.json"}
    bindings = as_json(raw["bindings.json"],"bindings.json")
    board = derive(raw,bindings)
    if "board.glb" in raw:
        model = raw["board.glb"]
    elif "board.obj" in raw:
        if "appearance" in src:
            model=with_authored_components(raw["board.obj"],raw.get("board.mtl",b""),board,src)
        else:
            model=obj_to_glb(raw["board.obj"],raw.get("board.mtl",b""),src.get("modelMatrix"))
    else:
        raise BoardError("缺少 board.obj 或 board.glb")
    unpack_glb(model)
    files.update({"board.glb":model, "board.json":json_bytes(board),"bindings.json":raw["bindings.json"]})
    manifest = dict(formatVersion=1,assets={k:digest(v) for k,v in files.items()},
                    **{key:src[key] for key in ("boardId","revision","source","exporterVersion","batchId")})
    if src.get("appearance"):
        manifest["appearance"]=src["appearance"]
    files["manifest.json"] = json_bytes(manifest)
    return files


def write_zip(files, path):
    path = Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, suffix=".tmp") as file:
        tmp = Path(file.name)
    try:
        with zipfile.ZipFile(tmp,"w") as archive:
            for name,data in sorted(files.items()):
                info = zipfile.ZipInfo(name,date_time=(2026,1,1,0,0,0))
                archive.writestr(info,data,compress_type=zipfile.ZIP_DEFLATED,compresslevel=7)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def check_batch(files):
    if "batch.json" in files:
        batch = as_json(files["batch.json"],"batch.json")
        source = as_json(files.get("source.json",b"{}"),"source.json")
        if any(batch.get(k)!=source.get(k) for k in ("boardId","revision","batchId")):
            raise BoardError("batch.json：导出批次或修订不一致")
        expected = {"placements.csv","netlist.net"} | ({"board.glb","board.obj","board.mtl"} & files.keys())
        hashes = batch.get("assets",{})
        if set(hashes)!=expected or any(digest(files[n])!=v for n,v in hashes.items()):
            raise BoardError("batch.json：原始导出资源与批次 SHA-256 不符")
        for record in batch.get("original",{}).values():
            name=record["path"]
            if name not in files or digest(files[name])!=record["sha256"]:
                raise BoardError("batch.json：原始导出记录未通过校验 "+name)


def build_package(raw_dir, out_zip):
    root = Path(raw_dir)
    names = ("source.json","placements.csv","netlist.net","bindings.json","board.glb","board.obj","board.mtl","batch.json")
    files = {name:(root/name).read_bytes() for name in names if (root/name).is_file()}
    if (root/"original").is_dir():
        for name in ("geometry.zip","geometry.obj","placements.csv","netlist.net"):
            original=root/"original"/name
            if original.is_file(): files["original/"+name]=original.read_bytes()
    check_batch(files)
    package = _assemble(files)
    write_zip(package,out_zip)
    return as_json(package["manifest.json"],"manifest.json")


def _read_files(path):
    if isinstance(path, (bytes,bytearray)):
        path = io.BytesIO(path)
    try:
        with zipfile.ZipFile(path) as archive:
            infos = archive.infolist()
            names = [i.filename for i in infos]
            if len(names)>140 or sum(i.file_size for i in infos)>MAX_TOTAL:
                raise BoardError("板卡包超过 48 MiB 或文件数限制")
            if len(names)!=len(set(names)) or any("\\" in n or n.startswith("/") or ".." in PurePosixPath(n).parts or ":" in n for n in names):
                raise BoardError("板卡包包含重复或非法路径")
            return {i.filename:archive.read(i) for i in infos if not i.is_dir()}
    except (zipfile.BadZipFile,OSError,RuntimeError) as exc:
        raise BoardError(f"板卡 ZIP 损坏或无法读取：{exc}") from exc


def _validated(path):
    files = _read_files(path)
    manifest = as_json(files.pop("manifest.json",b""),"manifest.json")
    if not isinstance(manifest,dict) or manifest.get("formatVersion")!=1:
        raise BoardError("manifest.json：不支持的板卡版本")
    assets = manifest.get("assets")
    if not isinstance(assets,dict) or set(assets)!=set(files):
        raise BoardError("manifest.json：资源清单和包内容不一致")
    for name,data in files.items():
        if digest(data)!=assets[name]:
            raise BoardError(f"{name}：SHA-256 校验失败")
    needed = {"raw/source.json","raw/placements.csv","raw/netlist.net","board.json","bindings.json","board.glb"}
    if needed-files.keys():
        raise BoardError(f"清单缺少必要资源 {', '.join(sorted(needed-files.keys()))}")
    src = as_json(files["raw/source.json"],"raw/source.json")
    for key in ("boardId","revision","batchId","source","exporterVersion"):
        if not isinstance(src.get(key),str) or src[key]!=manifest.get(key):
            raise BoardError(f"manifest.json：来源资料中的 {key} 不一致")
    return manifest, files


def load_package(path, bindings=None):
    manifest,files = _validated(path)
    unpack_glb(files["board.glb"])
    saved = as_json(files["bindings.json"],"bindings.json")
    raw = {k[4:]:v for k,v in files.items() if k.startswith("raw/")}
    board = derive(raw,saved)
    check_batch(raw)
    if json_bytes(board)!=json_bytes(as_json(files["board.json"],"board.json")):
        raise BoardError("board.json：派生数据与原始网表和坐标不一致")
    package = LoadedPackage(manifest=manifest,board=board,bindings=saved)
    package.raw = raw
    return rebind(package,bindings) if bindings is not None else package


class LoadedPackage(dict):
    """Only manifest, derived board and bindings are serialized by the HTTP API."""


def rebind(package, bindings):
    if not isinstance(package,LoadedPackage):
        raise BoardError("请从原始板卡包加载，再确认绑定")
    old_ports = package["bindings"]["ports"]
    new_ports = bindings.get("ports") if isinstance(bindings,dict) else None
    if not isinstance(new_ports,dict) or new_ports.keys()!=old_ports.keys():
        raise BoardError("bindings.json：重新绑定时须保留工程端口")
    for name,port in new_ports.items():
        if not isinstance(port,dict) or any(port.get(k)!=old_ports[name][k] for k in ("width","direction")):
            raise BoardError(f"bindings.json：{name} 的方向或位宽与 RTL 接口定义不一致")
    result = LoadedPackage(manifest=package["manifest"],board=derive(package.raw,bindings),bindings=bindings)
    result.raw=package.raw
    return result


def asset_bytes(path, name):
    _,files = _validated(path)
    if name not in files:
        raise BoardError(f"缺少资源 {name}")
    return files[name]
