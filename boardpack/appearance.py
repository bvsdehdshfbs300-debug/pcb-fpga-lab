"""Original parametric component bodies for the Field 01 teaching board."""
import math

COLORS = {
    "board":(.012,.13,.10), "edge":(.09,.19,.135),"silk":(.75,.83,.71),"gold":(.64,.40,.09),"pin":(.46,.48,.45),
    "black":(.024,.031,.033), "chip":(.036,.043,.046),"cap":(.10,.12,.13), "amber":(.36,.094,.015),
    "green":(.016,.20,.085),"housing":(.034,.039,.047),"red":(.36,.038,.026),"off":(.055,.059,.057),"white":(.70,.73,.67)
}
FONT = {
    "A":"010/101/111/101/101","B":"110/101/110/101/110","C":"111/100/100/100/111","D":"110/101/101/101/110","E":"111/100/110/100/111",
    "F":"111/100/110/100/100","G":"111/100/101/101/111","H":"101/101/111/101/101","I":"111/010/010/010/111","J":"001/001/001/101/111",
    "K":"101/101/110/101/101","L":"100/100/100/100/111","M":"101/111/111/101/101","N":"101/111/111/111/101","O":"111/101/101/101/111",
    "P":"110/101/110/100/100","Q":"111/101/101/111/001","R":"110/101/110/101/101","S":"111/100/111/001/111",
    "T":"111/010/010/010/010","U":"101/101/101/101/111","V":"101/101/101/101/010","W":"101/101/111/111/101","X":"101/101/010/101/101","Y":"101/101/010/010/010",
    "0":"111/101/101/101/111","1":"010/110/010/010/111","2":"110/001/010/100/111","3":"110/001/110/001/110","4":"101/101/111/001/001",
    "5":"111/100/111/001/110","6":"011/100/111/101/111","7":"111/001/010/010/010","8":"111/101/111/101/111","9":"111/101/111/001/110",
    "-":"000/000/111/000/000"," ":"000/000/000/000/000"
}

class Obj:
    def __init__(self,width,height):
        self.width,self.height=width,height
        self.rotation=0
        self.center=(0,0)
        self.lines, self.count = ["mtllib board.mtl"], 0
    def part(self,name):
        self.lines.append("o "+name)
    def polygon(self,points,color):
        self.lines.append("usemtl "+color)
        for x,y,z in points:
            if self.rotation:
                cx,cy=self.center
                tx,ty=x-cx,y-cy
                ca,sa=math.cos(self.rotation),math.sin(self.rotation)
                x,y=cx+tx*ca-ty*sa,cy+tx*sa+ty*ca
            self.lines.append(f"v {x-self.width/2:.4f} {z:.4f} {self.height/2-y:.4f}")
        self.lines.append("f "+" ".join(str(self.count+i+1) for i in range(len(points))))
        self.count+=len(points)
    def prism(self, poly, low, high, color, side=None):
        self.polygon([(x,y,high) for x,y in poly],color)
        self.polygon([(x,y,low) for x,y in reversed(poly)],side or color)
        for (x,y),(u,v) in zip(poly,poly[1:]+poly[:1]):
            self.polygon([(x,y,low),(u,v,low),(u,v,high),(x,y,high)],side or color)
    def box(self,x,y,w,h,low,high,color):
        self.prism([(x-w/2,y-h/2),(x+w/2,y-h/2),(x+w/2,y+h/2),(x-w/2,y+h/2)],low,high,color)
    def disc(self,x,y,r,low,high,color):
        self.prism([(x+r*math.cos(i*math.pi/12),y+r*math.sin(i*math.pi/12)) for i in range(24)],low,high,color)
    def rect(self,x,y,w,h,z,color):
        self.polygon([(x,y,z),(x+w,y,z),(x+w,y+h,z),(x,y+h,z)],color)
    def text(self,s,x,y,scale,z=.035,color="silk"):
        for char in s:
            for i,row in enumerate(FONT.get(char,FONT[" "]).split("/")):
                for j,on in enumerate(row):
                    if on=="1":
                        self.rect(x+j*scale,y+(4-i)*scale,scale,scale,z,color)
            x+=4*scale

def model(layout,width,height, shell=True, rotations=None):
    W,H=width,height
    o=Obj(W,H)
    if shell:
        o.part("PCB")
        outline=[(1.3,0),(W-1.3,0),(W,1.3),(W,H-1.3),(W-1.3,H),(1.3,H),(0,H-1.3),(0,1.3)]
        o.prism(outline,-1.6,0,"board","edge")
        o.part("Silkscreen")
        o.text("FPGA LAB",8,41,.51)
        o.text("LOGIC I-O",49,4,.34)
        o.text("FIELD 01",46,41,.32)
        o.rect(7,39.7,13,.14,.02,"silk")
    for ref,(kind,x,y) in layout.items():
        o.center=(x,y)
        o.rotation=math.radians((rotations or {}).get(ref,0))
        o.part(ref)
        if kind=="fiducial":
            o.disc(x,y,1.55,.01,.08,"gold")
            o.disc(x,y,.90,.081,.09,"black")
        elif kind=="fpga":
            o.box(x,y,19.95,19.95,.35,1.8,"chip")
            o.disc(x-8.9,y+8.9,.36,1.80,1.815,"cap")
            o.text("FPGA",x-2.1,y-.30,.25,1.82,"silk")
            for j in range(36):
                d=(j-17.5)*.5
                for sign in (-1,1):
                    o.box(x+d,y+sign*10.59,.27,1.58,.035,.32,"pin")
                    o.box(x+sign*10.59,y+d,1.58,.27,.035,.32,"pin")
            o.text(ref,x-1,y-13.1,.27)
        elif kind=="button":
            o.box(x,y,6.2,6.2,.1,1.55,"pin")
            for a in (-1,1):
                for b in (-1,1):
                    o.box(x+a*3.5,y+b*1.9,1.8,1,.0,.22,"pin")
            o.disc(x,y,2.35,1.55,3.7,"black")
            o.text(ref,x-2.1,y+4.7,.36)
        elif kind=="dip":
            o.box(x,y,5.2,6.3,0,2.6,"red")
            o.box(x,y,2.55,4.6,2.6,2.7,"black")
            o.box(x,y-.85,2.38,2.1,2.7,3.2,"white")
            o.text(ref,x-2.1,y+4.55,.36)
        elif kind=="led":
            o.box(x,y,4.7,2.6,.01,.2,"gold")
            o.box(x,y,3.5,2.95,.2,.58,"white")
            o.box(x,y,3.05,2.4,.58,1.9,"amber" if ref=="D1" else "green")
            o.text(ref,x-1.65,y+2.6,.34)
        elif kind=="sevenseg":
            o.box(x,y,12,18,.15,3.2,"housing")
            o.text(ref,x-2.4,y+10.2,.37)
        elif kind=="resistor":
            o.box(x,y,2.9,1.45,.0,.25,"pin")
            o.box(x,y,1.85,1.35,.25,.58,"chip")
            o.text(ref,x+2.1,y-.4,.18)
        elif kind=="connector":
            for j in range(8):
                for r in range(2):
                    tx,ty=x+(r-.5)*2.54,y+(3.5-j)*2.54
                    o.box(tx,ty,2.43,2.43,.06,1.3,"black")
                    o.box(tx,ty,.60,.60,1.3,2.9,"gold")
    return ("\n".join(o.lines)+"\n").encode(),("\n".join(f"newmtl {n}\nKd {r} {g} {b}" for n,(r,g,b) in COLORS.items())+"\n").encode()

