"""Convert flat-colour OBJ/MTL with polygonal faces to self-contained GLB 2.0."""
import json
import math
import struct
from collections import defaultdict
from .parsers import BoardError, decode, finite


def json_bytes(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def unpack_glb(data):
    if len(data) < 20 or struct.unpack_from("<4sII", data) != (b"glTF", 2, len(data)):
        raise BoardError("board.glb：文件头或长度无效")
    length, kind = struct.unpack_from("<I4s", data, 12)
    if kind != b"JSON" or 20+length > len(data):
        raise BoardError("board.glb：缺少 glTF JSON")
    model = json.loads(data[20:20+length].decode())
    for item in model.get("buffers", []) + model.get("images", []):
        if "uri" in item and not item["uri"].startswith("data:"):
            raise BoardError("board.glb：外部资源需要打包进 GLB")
    if not model.get("meshes") or not model.get("scenes"):
        raise BoardError("board.glb：未找到三维网格或场景")
    return model


def obj_to_glb(obj, mtl=b"", matrix=None):
    colors, color_name = {}, ""
    for line in decode(mtl,"board.mtl").splitlines():
        fields = line.strip().split()
        if fields[:1] == ["newmtl"]:
            color_name = " ".join(fields[1:])
        elif fields[:1] == ["Kd"] and color_name:
            colors[color_name] = [min(1,max(0, finite(x,"board.mtl"))) for x in fields[1:4]]
    positions, groups = [], defaultdict(list)
    group, mat = "Board", "default"
    for n, line in enumerate(decode(obj, "board.obj").splitlines(), 1):
        fields = line.split("#",1)[0].split()
        if not fields:
            continue
        label = f"board.obj:{n}"
        if fields[0] == "v":
            if len(fields) < 4:
                raise BoardError(f"{label}：三维顶点不完整")
            positions.append(tuple(finite(x,label) for x in fields[1:4]))
        elif fields[0] in {"o", "g"}:
            group = " ".join(fields[1:]) or "Board"
        elif fields[0] == "usemtl":
            mat = " ".join(fields[1:]) or "default"
        elif fields[0] == "f":
            face = []
            for item in fields[1:]:
                i = int(item.split("/", 1)[0])
                idx = i-1 if i>0 else len(positions)+i
                if i == 0 or not 0<=idx<len(positions):
                    raise BoardError(f"{label}：顶点编号越界")
                face.append(idx)
            if len(face)<3:
                raise BoardError(f"{label}：面至少需要三个顶点")
            for i in range(1,len(face)-1):
                groups[(group, mat)].append((face[0], face[i], face[i+1]))
    if not groups:
        raise BoardError("board.obj：缺少有面积的面")
    binary = bytearray()
    views, accessors, materials, meshes, nodes = [], [], [], [], []
    def attribute(values, bounds=False):
        view = len(views)
        blob = b"".join(struct.pack("<3f", *v) for v in values)
        views.append(dict(buffer=0,byteOffset=len(binary),byteLength=len(blob),target=34962))
        binary.extend(blob)
        entry = dict(bufferView=view, componentType=5126,count=len(values),type="VEC3")
        if bounds:
            entry.update(min=list(map(min,zip(*values))),max=list(map(max,zip(*values))))
        accessors.append(entry)
        return len(accessors)-1
    per_group = defaultdict(list)
    for (name, material), faces in groups.items():
        verts, normals = [], []
        for face in faces:
            a,b,c = [positions[i] for i in face]
            x,y,z = [b[i]-a[i] for i in range(3)]
            p,q,r = [c[i]-a[i] for i in range(3)]
            normal = (y*r-z*q,z*p-x*r,x*q-y*p)
            length = math.hypot(*normal)
            if length < 1e-12:
                continue
            verts.extend((a,b,c))
            normals.extend([tuple(v/length for v in normal)]*3)
        if not verts:
            continue
        attr = dict(POSITION=attribute(verts,True),NORMAL=attribute(normals))
        idx = next((i for i,m in enumerate(materials) if m["name"]==material), None)
        if idx is None:
            idx = len(materials)
            materials.append(dict(name=material,doubleSided=True,pbrMetallicRoughness=dict(baseColorFactor=colors.get(material,[0.5,0.5,0.5])+[1],metallicFactor=0.35 if material in {"metal","gold"} else 0,roughnessFactor=0.65)))
        per_group[name].append(dict(attributes=attr, material=idx))
    for name, primitives in per_group.items():
        nodes.append(dict(name=name, mesh=len(meshes)))
        meshes.append(dict(name=name,primitives=primitives))
    if not meshes:
        raise BoardError("board.obj：缺少有面积的面")
    roots = list(range(len(nodes)))
    if matrix is not None:
        if not isinstance(matrix, list) or len(matrix)!=16:
            raise BoardError("source.json：modelMatrix 须为列优先的 4×4 矩阵")
        nodes.append(dict(name="Calibration",matrix=[finite(v,"modelMatrix") for v in matrix],children=roots))
        roots = [len(nodes)-1]
    data = dict(asset=dict(version="2.0",generator="pcb-fpga-lab"), scene=0,scenes=[dict(nodes=roots)],nodes=nodes,meshes=meshes,materials=materials,
                buffers=[dict(byteLength=len(binary))],bufferViews=views,accessors=accessors)
    block = json_bytes(data)
    block += b" "*((-len(block))%4)
    total = 28+len(block)+len(binary)
    return struct.pack("<4sIII4s",b"glTF",2,total,len(block),b"JSON")+block+struct.pack("<I4s",len(binary),b"BIN\x00")+binary

def with_authored_components(obj, mtl, board, source):
    """Place explicitly selected local models on the calibrated raw PCB OBJ."""
    from .appearance import model
    library=source["appearance"]
    if library.get("library")!="field01-v1":
        raise BoardError("source.json：未知的器件外观库")
    refs=library.get("refs")
    if not isinstance(refs,list) or len(set(refs))!=len(refs):
        raise BoardError("source.json：appearance.refs 必须是唯一位号列表")
    parts={c["ref"]:c for c in board["components"]}
    if set(refs)-parts.keys() or set(refs)&set(source.get("modelRefs",[])):
        raise BoardError("source.json：原创替代模型位号不存在或与 EDA 原模型重复")
    if any(parts[r]["side"]!="top" or parts[r]["kind"] not in {"fpga","button","dip","led","sevenseg","connector","resistor","fiducial"} for r in refs):
        raise BoardError("source.json：器件外观库仅支持已定义的顶面器件")
    layout={r:(parts[r]["kind"],parts[r]["x"],parts[r]["y"]) for r in refs}
    rotations={r:parts[r]["rotation"] for r in refs}
    overlay, palette=model(layout,board["width"],board["height"],shell=False,rotations=rotations)
    transform=source.get("modelMatrix")
    if not isinstance(transform,list) or len(transform)!=16:
        raise BoardError("source.json：与原始 OBJ 合成时必须确认 modelMatrix")
    transform=[finite(v,"modelMatrix") for v in transform]
    merged=["o PCB"]
    count=0
    for line in decode(obj,"board.obj").splitlines():
        fields=line.split()
        if fields[:1]==["v"]:
            point=[finite(q,"board.obj") for q in fields[1:4]]+[1]
            pos=[sum(a*transform[j+4*i] for i,a in enumerate(point)) for j in range(3)]
            merged.append("v "+" ".join(f"{v:.7f}" for v in pos))
            count+=1
        elif fields[:1] in (["o"],["g"]):
            merged.append("o PCB_"+("_".join(fields[1:]) or "mesh"))
        elif fields[:1]==["usemtl"]:
            merged.append("usemtl eda_"+line.split(maxsplit=1)[1])
        else:
            merged.append(line)
    for line in overlay.decode().splitlines():
        fields=line.split()
        if fields[:1]==["f"]:
            merged.append("f "+" ".join(str(count+int(f)) for f in fields[1:]))
        else:
            merged.append(line)
    material=[]
    current=""
    display=library.get("materialOverrides",{})
    for line in decode(mtl,"board.mtl").splitlines():
        fields=line.split()
        if fields[:1]==["newmtl"]:
            current=line.split(maxsplit=1)[1]
            material.append("newmtl eda_"+current)
        elif fields[:1]==["Kd"] and current in display:
            rgb=display[current]
            if not isinstance(rgb,list) or len(rgb)!=3:raise BoardError("source.json：材质颜色需要 RGB 三分量")
            material.append("Kd "+" ".join(str(finite(v,"source.json")) for v in rgb))
        else:
            material.append(line)
    return obj_to_glb(("\n".join(merged)+"\n").encode(),("\n".join(material)+"\n").encode()+palette)
