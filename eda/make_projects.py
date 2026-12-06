"""Write an original editable EasyEDA Pro folder project, using the documented eprj3 log format."""
import hashlib
import json
from pathlib import Path
from make_fixtures import LAYOUT, ROOT, W, H, netlist
from boardpack.parsers import pads

STAMP = 1796505600000
def uid(key):
    return hashlib.sha256(("pcb-fpga-lab-eprj3/1/"+key).encode()).hexdigest()[:16]
def compact(obj):
    return json.dumps(obj,separators=(",",":"),ensure_ascii=False)
def mil(value):
    return round(value/.0254,5)

class Log:
    def __init__(self):
        self.rows=[]
    def add(self,typ,value,id=None):
        header=dict(type=typ,ticket=len(self.rows)+1)
        if id is not None: header["id"]=id
        self.rows.append(compact(header)+"||"+compact(value)+"|")
    def head(self,typ,id,title,**extra):
        self.add("DOCHEAD",dict(docType=typ,client=uid("client"),uuid=id,updateTime=STAMP,version=str(STAMP),editVersion="4.1.126",user={}))
        self.add("META",dict(title=title,source="",**extra),"META")

def attr_s(log,id,parent,key,value,x=None,y=None,show=False,part=None):
    d=dict(parentId=parent,key=key,value=value,keyVisible=False,valueVisible=show,x=x,y=y,rotation=0,color=None,fillColor=None,fontFamily=None,fontSize=7,
           strikeout=False,underline=False,italic=False,fontWeight=False,align="LEFT_BOTTOM",zIndex=len(log.rows)+1,locked=False,yAxisDirection="up")
    if part:
        d.update(partId=part,groupId="",version="2.0")
    log.add("ATTR",d,id)

def attr_p(log,id,parent,key,value,x=None,y=None,visible=False):
    log.add("ATTR",dict(partitionId="",groupId=0,parentId=parent,layerId=3,x=x,y=y,key=key,value=value,keyVisible=False,valueVisible=visible,
                        fontFamily="default",fontSize=45,strokeWidth=6,bold=False,italic=False,origin="CENTER_MIDDLE",angle=0,reverse=False,
                        expansion=0,mirror=False,locked=False,zIndex=len(log.rows)+1),id)

def layers(log):
    for layer,name,title,color in [(1,"TOP","Top Layer","#e44835"),(2,"BOTTOM","Bottom Layer","#2576cc"),(3,"TOP_SILK","Top Silkscreen","#efefcf"),
            (4,"BOT_SILK","Bottom Silkscreen","#ca8caa"),(5,"TOP_SOLDER_MASK","Top Solder Mask","#873d99"),(6,"BOT_SOLDER_MASK","Bottom Solder Mask","#8d38ba"),
            (7,"TOP_PASTE_MASK","Top Paste Mask","#7d9d9d"),(8,"BOT_PASTE_MASK","Bottom Paste Mask","#608090"),(11,"OUTLINE","Board Outline","#ffd046"),
            (12,"MULTI","Multi-Layer","#bdaeaf"),(48,"COMPONENT_SHAPE","Component Shape","#527570")]:
        log.add("LAYER",dict(layerId=layer,layerType=name,layerName=title,use=True,show=True,locked=False,activeColor=color,activateTransparency=1,
                            inactiveColor=color,inactiveTransparency=.5),compact(["LAYER",layer]))
    log.add("ACTIVE_LAYER",dict(layerId=1),"ACTIVE_LAYER")
    log.add("CANVAS",dict(originX=0,originY=0,unit="mm",gridXSize=5,gridYSize=5,snapXSize=5,snapYSize=5,gridType="OUTLETS",multiGridType="NONE",
                        multiGridRatio=5,highlightValue=.5,layerBrightness="NORMAL"),"CANVAS")

TITLES={"fpga":"iCE40HX1K-TQ144","button":"Momentary-NO","dip":"SPST-DIP","led":"LED-1206","sevenseg":"SEG7-AH-module","connector":"Header-2x8",
        "resistor":"R-0805","fiducial":"FID-1mm"}
def layout_pads(kind,signal_pins):
    if kind=="fpga":
        result={}
        for j in range(36):
            d=8.75-.5*j
            for n,x,y,w,h in [(j+1,-10.7,d,1.4,.29),(j+37,-d,-10.7,.29,1.4),(j+73,10.7,-d,1.4,.29),(j+109,d,10.7,.29,1.4)]:
                result[str(n)]=(x,y,w,h)
        return result
    if kind=="connector":
        return {str(1+2*j+r):((r-.5)*2.54,(3.5-j)*2.54,1.62,1.62) for j in range(8) for r in range(2)}
    if kind=="sevenseg":
        return {p:((-1 if i<4 else 1)*4.8,(1.5-i%4)*2.54,1.5,1.5) for i,p in enumerate([*"ABCDEFG","EN"])}
    if kind=="fiducial":return {"1":(0,0,1,1)}
    sep,w,h={"resistor":(1.12,1.17,1.45),"led":(1.65,1.5,1.8),"button":(3.4,1.8,2.3),"dip":(2.6,1.6,2.1)}[kind]
    return {p:(x,0,w,h) for p,x in zip(("A","K") if kind=="led" else ("1","2"),(-sep,sep))}

def sym_positions(pins):
    half=(len(pins)+1)//2
    output={}
    for j,pin in enumerate(pins):
        left=j<half
        output[pin]=(-55 if left else 55, (half//2-(j%half))*15,1 if left else -1)
    return output

def library(log, ref, kind, pins):
    label=TITLES[kind]
    title=label+"-"+ref
    sym,foot,dev=[uid(t+"/"+ref) for t in ("sym","foot","dev")]
    part=title+".1"
    pos=sym_positions(pins)
    top=max((y for x,y,d in pos.values()),default=0)+12
    bottom=min((y for x,y,d in pos.values()),default=0)-12
    log.head("SYMBOL",sym,title,description="",tags=[],docType=2)
    log.add("CANVAS",dict(originX=0,originY=0,yAxisDirection="up"),"CANVAS")
    log.add("PART",dict(BBOX=[-55,bottom,55,top],title=part),part)
    attr_s(log,"a-symbol","", "Symbol",title,part=part)
    attr_s(log,"a-prefix","","Designator",ref[0]+"?",part=part)
    log.add("RECT",dict(partId=part,groupId="",locked=False,zIndex=3,dotX1=-40,dotY1=top,dotX2=40,dotY2=bottom,radiusX=0,radiusY=0,
                        rotation=0,strokeColor=None,strokeStyle=None,fillColor=None,strokeWidth=1,fillStyle=None,yAxisDirection="up"),"rect")
    for i,(n,(x,y,d)) in enumerate(pos.items()):
        pid="pin-"+n
        log.add("PIN",dict(partId=part,groupId="",locked=False,zIndex=i+4,display=True,x=x,y=y,length=15,rotation=0 if d==1 else 180,
                            color=None,pinShape="NONE",yAxisDirection="up"),pid)
        for key,value in [("Pin Name",n),("Pin Number",n),("Pin Type","Undefined")]:
            attr_s(log,pid+key.replace(" ",""),pid,key,value,x+5*d,y+1,key=="Pin Number",part)
    log.head("FOOTPRINT",foot,title,description="",tags=[])
    layers(log)
    for n,(x,y,w,h) in layout_pads(kind,pins).items():
        log.add("PAD",dict(groupId=0,netName="",layerId=1,num=n,centerX=mil(x),centerY=mil(y),padAngle=0,hole=None,
                       defaultPad=dict(padType="RECT",width=mil(w),height=mil(h),radius=0),specialPad=[],padOffsetX=0,padOffsetY=0,relativeAngle=0,
                       plated=True,padType="NORMAL",topSolderExpansion=None,bottomSolderExpansion=None,topPasteExpansion=None,bottomPasteExpansion=None,
                       locked=False,zIndex=1,connectMode=None,spokeSpace=None,spokeWidth=None,spokeAngle=None,padLen=0),"pad-"+n)
    w,h={"fpga":(20,20),"led":(3.2,1.8),"button":(6.2,6.2),"dip":(5.2,6.3),"sevenseg":(12,18),"resistor":(2.1,1.25),"connector":(5,20.3),"fiducial":(1.4,1.4)}[kind]
    for layer in (3,48):
        log.add("POLY",dict(groupId=0,netName="",layerId=layer,width=mil(.12),path=["R",mil(-w/2),mil(h/2),mil(w),mil(h),0,0],locked=False,
                            zIndex=2,polyType="NORMAL"),f"outline{layer}")
    attr_p(log,"a-foot","","Footprint",title)
    log.head("DEVICE",dev,title,tags=[],images=[],attributes={"Symbol":sym,"Footprint":foot,"Designator":ref[0]+"?","Add into BOM":"yes","Convert to PCB":"yes"})

def project(revision):
    base=ROOT/"eda"/"projects"/revision
    for part in ("sch/Schematic1","pcb"): (base/part).mkdir(parents=True,exist_ok=True)
    board,schematic,page,pcb=[uid(revision+"/"+k) for k in ("board","schematic","page","pcb")]
    nets,pinmap=pads(netlist(revision))
    by_ref={r:{} for r in LAYOUT}
    for ep,(net,_) in pinmap.items():
        r,n=ep.split(".")
        by_ref[r][n]=net
    library_log=Log()
    for ref,(kind,x,y) in LAYOUT.items():
        library(library_log,ref,kind,list(by_ref[ref]) or ["1"])
    sch=Log()
    sch.head("SCH_PAGE",page,"P1",schematic=schematic,zIndex=1)
    sch.add("CANVAS",dict(originX=0,originY=0,yAxisDirection="up"),"CANVAS")
    pc=Log()
    pc.head("PCB",pcb,"PCB1",board=board,parent="",zIndex=1)
    layers(pc)
    pc.add("D3_ATTRIBUTE",dict(materials="substrate_yellow",silkTechnology="standardSilk",backgroundColor="#000000",
                               boardColor="green",sprayColor="gold",layerExpose=0,substrateHeight=1.6),"D3_ATTRIBUTE")
    pc.add("POLY",dict(partitionId="",groupId=0,netName="",layerId=11,width=5,path=["R",0,mil(H),mil(W),mil(H),0,38],locked=False,zIndex=1,polyType="NORMAL"),"border")
    for net in ["",*nets]:
        pc.add("NET",dict(netType=None,specialColor=None,retLine=True,differentialName=None,isPositiveNet=False,equalLengthGroupName=None),compact(["NET",net]))
    for index,(ref,(kind,bx,by)) in enumerate(LAYOUT.items()):
        pmap=by_ref[ref]
        title=TITLES[kind]+"-"+ref; sid=uid("placed/"+ref); dev=uid("dev/"+ref); sym=uid("sym/"+ref); foot=uid("foot/"+ref)
        cx=150+(index%4)*310; cy=950-(index//4)*210
        pos=sym_positions(list(pmap) or ["1"])
        sch.add("COMPONENT",dict(partId=title+".1",x=cx,y=cy,rotation=0,isMirror=False,attrs={"Footprints":"[]","Devices":"[]","Symbols":"[]"},
                                 zIndex=index+1,yAxisDirection="up"),sid)
        for k,v in {"Symbol":sym,"Device":dev,"Footprint":foot,"Designator":ref,"Unique ID":sid,"Value":("330R" if ref in {"R1","R2"} else "10k" if kind=="resistor" else TITLES[kind]),
                    "Add into BOM":"yes","Convert to PCB":"yes"}.items():
            attr_s(sch,uid(ref+k),sid,k,v,cx-40,cy+max(y for x,y,d in pos.values())+16,k=="Designator")
        for pin,net in pmap.items():
            x,y,d=pos[pin]; sx=cx+x; sy=cy+y; ex=sx-30*d
            wid=uid("wire/"+ref+"/"+pin)
            sch.add("WIRE",dict(zIndex=len(sch.rows)+1),wid)
            sch.add("LINE",dict(fillColor=None,fillStyle=None,strokeColor=None,strokeStyle=None,strokeWidth=None,startX=sx,startY=sy,endX=ex,endY=sy,
                                lineGroup=wid,yAxisDirection="up"),uid(wid+"/line"))
            attr_s(sch,uid(wid+"/net"),wid,"NET",net,min(sx,ex),sy+1,True)
        pc.add("COMPONENT",dict(partitionId="",groupId=0,layerId=1,x=mil(bx),y=mil(by),angle=0,attrs={"Unique ID":sid},
                                 locked=False,zIndex=-1,pinSwap=False,pinSwapInfo={},footprintPrimitives=True),sid)
        for key,value in {"Footprint":foot,"Device":dev,"Designator":ref}.items():
            attr_p(pc,uid(ref+"/p/"+key),sid,key,value,mil(bx),mil(by+(11.8 if kind=="fpga" else 3)),key=="Designator")
        for pin,net in pmap.items():
            pc.add("PAD_NET",dict(partitionId="",padNet=net,padLen=None,propagationDelay=None,attrsMap={}),compact(["PAD_NET",sid,pin,"pad-"+pin]))
    from route_project import route_board
    lines,vias=route_board(LAYOUT,layout_pads,nets,W,H)
    for i,(net,layer,a,b) in enumerate(lines):
        pc.add("LINE",dict(partitionId="",groupId=0,netName=net,layerId=layer,startX=mil(a[0]),startY=mil(a[1]),
                           endX=mil(b[0]),endY=mil(b[1]),width=mil(.18),locked=False,zIndex=3),uid(f"trace/{i}"))
    for i,(net,x,y) in enumerate(vias):
        pc.add("VIA",dict(partitionId="",groupId=0,netName=net,ruleName="",centerX=mil(x),centerY=mil(y),holeDiameter=mil(.25),
                          viaDiameter=mil(.50),viaType="NORMAL",topSolderExpansion=None,bottomSolderExpansion=None,locked=False,
                          unusedInnerLayers=[],propagationDelay=0),uid(f"via/{i}"))
    def file(path,log):
        path.write_text("\n".join(library_log.rows+log.rows)+"\n",encoding="utf8",newline="\n")
    file(base/"sch/Schematic1/P1.esch2",sch);file(base/"pcb/PCB1.epcb2",pc)
    config=Log()
    config.head("SCH",schematic,"Schematic1",board=board,zIndex=None)
    (base/"sch/Schematic1/Schematic1.ecfg").write_text("\n".join(config.rows)+"\n",encoding="utf8",newline="\n")
    name="FPGA-Lab-"+revision
    profile=dict(boards={board:dict(uuid=board,title="Board1",zIndex=1)},
                 schematics={schematic:dict(uuid=schematic,name="Schematic1",board=board,source="",version=str(STAMP),updateTime=STAMP)},
                 sheets={page:dict(uuid=page,title="P1",schematic_uuid=schematic,zIndex=1,source="",version=str(STAMP),updateTime=STAMP)},
                 pcbs={pcb:dict(uuid=pcb,title="PCB1",board=board,parent_uuid="",source="",version=str(STAMP),updateTime=STAMP)},
                 panels={},blockSymbols={},simSchematics={},simulations={})
    data=dict(name=name,content="Original, unmanufactured interactive FPGA teaching board. Revision "+revision,format="folder",profile=profile,
              boards=[],archive=False,cbb_project=0,block_symbol_attrs_groups={},branch_uuid="",config={},ticket=1,g_ticket=1)
    (base/(name+".eprj3")).write_text(json.dumps(data,indent=2)+"\n",encoding="utf8")
    print(revision,pcb,schematic,page)

if __name__=="__main__":
    for rev in "AB": project(rev)
