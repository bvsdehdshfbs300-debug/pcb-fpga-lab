"""Regenerate the original, self-contained reference boards. No proprietary EDA assets are used."""
from pathlib import Path
import json
import math
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from boardpack import build_package, digest, write_zip
import zipfile

W,H = 76,48
LAYOUT = {
    "U1":("fpga",31,18), "SW1":("button",12,13), "SW2":("dip",12,29),
    "D1":("led",25,38), "D2":("led",39,38), "DS1":("sevenseg",56,24),
    "J1":("connector",70.27,21.89), "R1":("resistor",25,33), "R2":("resistor",39,33), "R3":("resistor",12,7), "R4":("resistor",12,23),
    "F1":("fiducial",3,3),"F2":("fiducial",73,3),"F3":("fiducial",3,45),"F4":("fiducial",73,45)
}
from boardpack.appearance import model

def binding():
    def port(direction,*nets): return dict(direction=direction,width=len(nets),nets=list(nets))
    ports={"clk_i":port("input","CLK"),"rst_i":port("input","RESET"),"key_i":port("input","KEY_IN"),"sw_i":port("input","SW_IN"),
           "led_o":port("output","LED_OUT"),"spare_o":port("output","LED_SPARE"),
           "seg_o":port("output",*["SEG_"+s for s in "ABCDEFG"]),"digit_o":port("output","DIGIT_EN")}
    parts={ref:{"kind":row[0]} for ref,row in LAYOUT.items()}
    for ref,pin in (("SW1","1"),("SW2","1"),("D1","A"),("D2","A")):
        parts[ref]["signalPins"]={pin:{"role":"value","activeLow":False}}
    for ref in ("R1","R2"):
        parts[ref]["seriesPins"]=["1","2"]
    parts["DS1"]["signalPins"]={s:dict(role=s.lower(),activeLow=False) for s in "ABCDEFG"}
    parts["DS1"]["signalPins"]["EN"]=dict(role="digit",activeLow=False)
    return dict(ports=ports, components=parts,clock="clk_i",reset="rst_i", clockEdge="rising",
                buttonReleased=0, buttonPressed=1, segmentOrder="abcdefg", digitEnable="active-high")

def netlist(rev):
    nets={"CLK":["U1.21","J1.1"],"RESET":["U1.24","J1.2"],"KEY_IN":["U1.25","SW1.1","R3.1"],"SW_IN":["U1.26","SW2.1","R4.1"],
          "LED_OUT":["U1.28","R1.1" if rev=="A" else "R2.1"],"LED_SPARE":["U1.31","R2.1" if rev=="A" else "R1.1"],
          "LED1_ANODE":["R1.2","D1.A"],"LED2_ANODE":["R2.2","D2.A"],
          "GND":["D1.K","D2.K","R3.2","R4.2","U1.13","J1.4"],"VCC":["SW1.2","SW2.2","U1.6","J1.3"],"DIGIT_EN":["U1.49","DS1.EN"]}
    for i,s in enumerate("ABCDEFG"):
        nets["SEG_"+s]=[f"U1.{[37,38,39,41,42,43,44][i]}","DS1."+s]
    out=["*PADS-PCB*","*PART*"]+[f"{r} {k.upper()}" for r,(k,_,_) in LAYOUT.items() if k!="fiducial"]+["*NET*"]
    for net,items in nets.items():
        out.extend(["*SIGNAL* "+net," ".join(items)])
    return ("\n".join(out+["*END*",""])).encode()

def main():
    def js(value):
        return (json.dumps(value,ensure_ascii=False,indent=2)+"\n").encode()
    obj,mtl=model(LAYOUT,W,H)
    for rev in "AB":
        out=ROOT/"eda"/"fixtures"/rev
        out.mkdir(parents=True,exist_ok=True)
        src=dict(boardId="fpga-lab-01",revision=rev,source="原创教学参考夹具（程序生成的 PADS 网表、坐标和 OBJ）",exporterVersion="lab-fixture 1.0",
                 batchId="fixture-01-"+rev,width=W,height=H,placementUnit="mm",
                 fiducials=[dict(ref=r,target=list(LAYOUT[r][1:])) for r in ("F1","F2","F3","F4")],modelRefs=list(LAYOUT))
        rows=["Designator\tMid X\tMid Y\tLayer\tRotation"]+[f"{ref}\t{x}mm\t{y}mm\tTop\t0" for ref,(_,x,y) in LAYOUT.items()]
        files={"placements.csv":("\r\n".join(rows)+"\r\n").encode("utf-16"),"netlist.net":netlist(rev),"board.obj":obj,"board.mtl":mtl}
        batch={k:src[k] for k in ("boardId","revision","batchId")}
        batch["assets"]={k:digest(v) for k,v in files.items()}
        files.update({"source.json":js(src),"batch.json":js(batch),"bindings.json":js(binding())})
        for name,data in files.items():
            (out/name).write_bytes(data)
        build_package(out,ROOT/"examples"/"boards"/"fixtures"/(rev+".board.zip"))

    # Keep one intentionally invalid handoff for the import wizard's error path.
    with zipfile.ZipFile(ROOT/"examples"/"boards"/"fixtures"/"A.board.zip") as archive:
        files={i.filename:archive.read(i) for i in archive.infolist()}
    bindings=json.loads(files["bindings.json"])
    bindings["ports"]["led_o"]["nets"]=["LED_OUT_MISSING"]
    files["bindings.json"]=js(bindings)
    manifest=json.loads(files["manifest.json"])
    manifest["assets"]["bindings.json"]=digest(files["bindings.json"])
    files["manifest.json"]=js(manifest)
    write_zip(files,ROOT/"examples"/"boards"/"errors"/"missing-network.board.zip")

if __name__=="__main__":
    main()
