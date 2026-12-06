"""Check the A/B source, exported CAD data, node bindings and local copper continuity."""
import argparse
from collections import defaultdict
from pathlib import Path
import json
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from boardpack import asset_bytes, digest, load_package
from boardpack.parsers import pads, placements


def read_records(path, category):
    active=None
    for line in path.read_text(encoding="utf8").splitlines():
        header,body=map(json.loads,line.removesuffix("|").split("||",1))
        if header["type"]=="DOCHEAD":active=body["docType"]
        if active==category:yield header,body


class Connections:
    def __init__(self):
        self.parent={}
    def find(self,p):
        if p not in self.parent:self.parent[p]=p
        if self.parent[p]!=p:self.parent[p]=self.find(self.parent[p])
        return self.parent[p]
    def connect(self,a,b):
        self.parent[self.find(a)]=self.find(b)


def check(revision):
    base=ROOT/"eda"/"exports"/revision
    project=ROOT/"eda"/"projects"/revision
    source=json.loads((base/"source.json").read_text(encoding="utf8"))
    assert all(digest((project/name).read_bytes())==sha for name,sha in source["projectSource"].items()), "导出所用工程文件已变化"
    package=ROOT/"examples"/"boards"/(revision+".board.zip")
    loaded=load_package(package)
    records=list(read_records(project/"pcb"/"PCB1.epcb2","PCB"))
    fp_pads={}
    footprint=None
    for line in (project/"pcb"/"PCB1.epcb2").read_text(encoding="utf8").splitlines():
        h,b=map(json.loads,line.removesuffix("|").split("||",1))
        if h["type"]=="DOCHEAD":footprint=b["uuid"] if b["docType"]=="FOOTPRINT" else None
        if footprint and h["type"]=="PAD":fp_pads[(footprint,h["id"])]=(b["centerX"],b["centerY"])
    groups=defaultdict(dict)
    for h,b in records:
        if h["type"]=="COMPONENT":groups[h["id"]].update(x=b["x"],y=b["y"])
        if h["type"]=="ATTR" and b["parentId"]:groups[b["parentId"]][b["key"]]=b["value"]
    by_net=defaultdict(dict)
    for h,b in records:
        if h["type"]!="PAD_NET":continue
        _,parent,num,local_id=json.loads(h["id"])
        part=groups[parent]
        dx,dy=fp_pads[part["Footprint"],local_id]
        by_net[b["padNet"]][part["Designator"]+"."+num]=(part["x"]+dx,part["y"]+dy)
    raw_nets,_=pads((base/"netlist.net").read_bytes())
    assert {n:set(p) for n,p in by_net.items()}=={n:set(p) for n,p in raw_nets.items()}, "PCB 焊盘网络与原理图导出不一致"
    raw_points=placements((base/"placements.csv").read_bytes())
    for p in groups.values():
        r=raw_points[p["Designator"]]
        assert abs(r["rawX"]-p["x"]*.0254)<.01 and abs(r["rawY"]-p["y"]*.0254)<.01, p
    # Compare independent file records in micrometres. Split tracks at all same-net pad,
    # track-end and via centres to count a T-junction on the middle of an existing segment.
    layers=defaultdict(list); all_vias=defaultdict(list)
    def pt(layer,x,y):return (layer,round(x*25.4),round(y*25.4))
    for h,b in records:
        if h["type"]=="LINE":
            layer=b["layerId"]
            layers[b["netName"]].append((pt(layer,b["startX"],b["startY"]),pt(layer,b["endX"],b["endY"])))
        if h["type"]=="VIA":
            all_vias[b["netName"]].append([pt(layer,b["centerX"],b["centerY"]) for layer in (1,2)])
    for net,positions in by_net.items():
        groupset=Connections()
        terminals=[pt(1,x,y) for x,y in positions.values()]
        points=set(terminals)
        for a,b in layers[net]+all_vias[net]:points.update([a,b]);groupset.connect(a,b)
        for a,b in layers[net]:
            l,x,y=a;dx,dy=b[1]-x,b[2]-y
            for p in points:
                if p[0]!=l:continue
                u,v=p[1]-x,p[2]-y
                if u*dy==v*dx and 0<=dx*u+dy*v<=dx*dx+dy*dy:groupset.connect(a,p)
        assert len({groupset.find(p) for p in terminals})==1, "铜线未连续 "+net
    result=dict(revision=revision,batchId=source["batchId"],exporter=source["exporterVersion"],boardId=source["boardId"],nativeFiles=len(source["projectSource"]),
                components=len(raw_points),nets=len(raw_nets),padEndpoints=sum(map(len,raw_nets.values())),tracks=sum(map(len,layers.values())),
                vias=sum(map(len,all_vias.values())),calibrationErrorsMm=loaded["board"]["calibration"]["errorsMm"],mirrored=loaded["board"]["calibration"]["mirrored"],
                glbBytes=len(asset_bytes(package,"board.glb")),hashes={k:loaded["manifest"]["assets"][k] for k in ("bindings.json","raw/placements.csv","raw/netlist.net","raw/board.obj","board.glb")},
                leds={c["ref"]:c["signals"][0] for c in loaded["board"]["components"] if c["kind"]=="led"})
    return result,raw_nets,raw_points


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path)
    args=parser.parse_args()
    a,an,ap=check("A"); b,bn,bp=check("B")
    assert ap==bp
    assert a["hashes"]["bindings.json"]==b["hashes"]["bindings.json"]
    changed=sorted(n for n in an.keys()|bn.keys() if set(an[n])!=set(bn[n]))
    assert changed==["LED_OUT","LED_SPARE"]
    assert a["leds"]["D1"]["port"]==b["leds"]["D2"]["port"]=="led_o"
    report=json.dumps(dict(revisions=[a,b],changedNets=changed),ensure_ascii=False,indent=2)+"\n"
    if args.output:args.output.write_text(report,encoding="utf8")
    else:print(report)

if __name__=="__main__":main()
