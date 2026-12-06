"""Read JLC placement tables and PADS ASCII netlists; retain the source location of errors."""
import csv
import io
import math
import re


class BoardError(ValueError):
    pass


def decode(data, filename):
    encodings = ["utf-16"] if data.startswith((b"\xff\xfe", b"\xfe\xff")) else ["utf-8-sig", "gb18030"]
    for enc in encodings:
        try:
            return data.decode(enc)
        except UnicodeError:
            pass
    raise BoardError(f"{filename}：无法识别文本编码")


def finite(value, label):
    try:
        result = float(value)
        if math.isfinite(result):
            return result
    except (TypeError, ValueError):
        pass
    raise BoardError(f"{label}：需要有限数值")


def placements(data, unit="mm"):
    text = decode(data, "placements.csv")
    lines = [line for line in text.splitlines() if line.strip()]
    match_header = re.compile(r"(?:Designator|RefDes|位号|参考编号)", re.I)
    start = next((i for i, line in enumerate(lines) if match_header.search(line)), None)
    if start is None:
        raise BoardError("placements.csv：缺少位号表头")
    sep = "\t" if "\t" in lines[start] else ","
    rows = csv.reader(io.StringIO("\n".join(lines[start:])), delimiter=sep)
    headers = [re.sub(r"[ _-]", "", h.strip().casefold()) for h in next(rows)]

    def column(*aliases):
        for i, h in enumerate(headers):
            if re.sub(r"\((?:mm|mil|in)\)$", "", h) in aliases:
                return i
        raise BoardError(f"placements.csv：缺列 {aliases[0]}")

    ref_col = column("designator", "refdes", "位号", "参考编号")
    x_col, y_col = column("midx", "centerx", "x", "中心x", "中点x"), column("midy", "centery", "y", "中心y", "中点y")
    side_col, rot_col = column("layer", "side", "层", "板面"), column("rotation", "rotate", "角度", "旋转")
    factors = {"mm": 1, "mil": 0.0254, "in": 25.4}
    if unit not in factors:
        raise BoardError("source.json：placementUnit 仅支持 mm、mil、in")

    def length(value, idx, label):
        value = value.strip().lower()
        suffix = re.search(r"(mm|mil|in)$", value)
        header_unit = re.search(r"\((mm|mil|in)\)$", headers[idx])
        u = suffix[1] if suffix else header_unit[1] if header_unit else unit
        return finite(value[:suffix.start()] if suffix else value, label) * factors[u]

    result = {}
    for line, vals in enumerate(rows, start + 2):
        label = f"placements.csv:{line}"
        if len(vals) <= max(ref_col, x_col, y_col, side_col, rot_col):
            raise BoardError(f"{label}：坐标行缺列")
        ref = vals[ref_col].strip()
        if not ref or ref in result:
            raise BoardError(f"{label}：位号为空或重复 {ref}")
        side = vals[side_col].strip().casefold()
        if side in {"top", "toplayer", "top layer", "t", "顶层"}:
            side = "top"
        elif side in {"bottom", "bottomlayer", "bottom layer", "b", "底层"}:
            side = "bottom"
        else:
            raise BoardError(f"{label}：未知板面 {side}")
        result[ref] = dict(rawX=length(vals[x_col], x_col, label), rawY=length(vals[y_col], y_col, label),
                           rotation=finite(vals[rot_col].strip().rstrip("°"), label), side=side, placementLine=line)
    return result


def pads(data):
    text = decode(data, "netlist.net")
    nets, pins, current, in_net = {}, {}, None, False
    for n, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if line == "*NET*":
            in_net = True
            continue
        if line == "*END*" or line.startswith("*END* "):
            break
        if not line or not in_net:
            continue
        loc = f"netlist.net:{n}"
        if line.startswith("*SIGNAL*"):
            current = line[8:].strip()
            if not current or current in nets:
                raise BoardError(f"{loc}：空网络或重复网络 {current}")
            nets[current] = []
            continue
        if line.startswith("*"):
            raise BoardError(f"{loc}：当前 PADS 子集不支持 {line[:50]}")
        if current is None:
            raise BoardError(f"{loc}：缺少 *SIGNAL* 网络")
        for endpoint in line.split():
            ref, dot, pin = endpoint.rpartition(".")
            if not dot or not ref or not pin or endpoint in pins:
                raise BoardError(f"{loc}：引脚格式错误或网络归属重复 {endpoint}")
            pins[endpoint] = (current, n)
            nets[current].append(endpoint)
    if not nets or any(not items for items in nets.values()):
        raise BoardError("netlist.net：需要含有引脚的 PADS *NET* / *SIGNAL* 网络")
    return nets, pins


def calibrate(points, fids):
    if not isinstance(fids, list) or len(fids) < 3:
        raise BoardError("source.json：需要至少三个不共线基准点")
    def point(item):
        ref = item["ref"]
        if ref not in points:
            raise BoardError(f"source.json：坐标表缺少基准点 {ref}")
        if not isinstance(item["target"], list) or len(item["target"]) != 2:
            raise BoardError(f"source.json：{ref} 目标坐标须是二维数组")
        return (points[ref]["rawX"], points[ref]["rawY"]), tuple(finite(v, ref) for v in item["target"])
    pairs = [point(x) for x in fids]
    (a, t), (b, u), (c, v) = pairs[:3]
    dx, dy, ex, ey = b[0]-a[0], b[1]-a[1], c[0]-a[0], c[1]-a[1]
    det = dx*ey - ex*dy
    if abs(det) < 1e-6:
        raise BoardError("source.json：源基准点共线")
    coeff = []
    for i in range(2):
        m = ((u[i]-t[i])*ey - (v[i]-t[i])*dy) / det
        k = ((v[i]-t[i])*dx - (u[i]-t[i])*ex) / det
        coeff.append((m, k, t[i]-m*a[0]-k*a[1]))
    def transform(x, y):
        return [round(m*x+k*y+d, 6) for m,k,d in coeff]
    (m,k,_), (h,j,_) = coeff
    scale_x, scale_y = math.hypot(m,h), math.hypot(k,j)
    if max(abs(scale_x-1), abs(scale_y-1), abs(m*k+h*j)) > 0.02:
        raise BoardError("source.json：基准点显示单位、长度或正交性不符，检查毫米和目标坐标")
    errors = [math.dist(transform(*s), dest) for s,dest in pairs]
    if max(errors) > 0.25:
        raise BoardError(f"source.json：基准复核误差 {max(errors):.3f} mm 超过 0.25 mm")
    return dict(matrix=coeff, mirrored=m*j-k*h<0, fiducials=fids, errorsMm=errors), transform

