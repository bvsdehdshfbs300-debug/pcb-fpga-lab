"""Two-layer grid routing for the original teaching board only. Dimensions are in mm."""
import heapq
import math
from collections import defaultdict

STEP=.25

def route_board(layout, pads_by_kind, nets, width, height, seed=0):
    max_x,max_y=round(width/STEP),round(height/STEP)
    taken=[defaultdict(set),defaultdict(set)]
    pad_sites, physical={},set()
    endpoints={pin:net for net,pins in nets.items() for pin in pins}
    def pos(mm):
        return int(round(mm/STEP))
    for ref,(kind,px,py) in layout.items():
        for pin,(dx,dy,w,h) in pads_by_kind(kind,{}).items():
            x,y=px+dx,py+dy
            full=ref+"."+pin
            net=endpoints.get(full,"unused/"+full)
            pad_sites[full]=(x,y)
            for i in range(math.ceil((x-w/2-.21)/STEP),math.floor((x+w/2+.21)/STEP)+1):
                for j in range(math.ceil((y-h/2-.21)/STEP),math.floor((y+h/2+.21)/STEP)+1):
                    taken[0][i,j].add(net)
                    physical.add((i,j))
    around=[(0,0),(1,0),(-1,0),(0,1),(0,-1)]
    via_clear=[(i,j) for i in range(-2,3) for j in range(-2,3) if i*i+j*j<=4]
    def free(x,y,l,net):
        entries=taken[l].get((x,y))
        return not entries or len(entries)==1 and net in entries
    def can_via(x,y,net):
        return all((x+i,y+j) not in physical and free(x+i,y+j,0,net) and free(x+i,y+j,1,net) for i,j in around)
    def find(start, goal, net):
        opened=[(0,0,start)]
        costs={start:0}
        prev={}
        while opened:
            _,g,node=heapq.heappop(opened)
            if costs[node]!=g:continue
            x,y,l=node
            if node==goal:break
            nexts=[((x+1,y,l),1),((x-1,y,l),1),((x,y+1,l),1),((x,y-1,l),1)]
            if can_via(x,y,net):nexts.append(((x,y,1-l),14))
            for other,weight in nexts:
                i,j,k=other
                if not(2<=i<max_x-1 and 2<=j<max_y-1) or not free(i,j,k,net):continue
                cost=g+weight
                if cost>=costs.get(other,1e12):continue
                costs[other]=cost
                prev[other]=node
                h=abs(i-goal[0])+abs(j-goal[1])+(14 if k!=goal[2] else 0)
                heapq.heappush(opened,(cost+h,cost,other))
        else:
            raise ValueError(f"线路无法布通 {net} {start} → {goal}：搜索 {len(costs)} 个点")
        path=[goal]
        while path[-1]!=start:path.append(prev[path[-1]])
        return path[::-1]

    lines,vias=[],[]
    def line(net,layer,a,b):
        if a!=b:lines.append((net,layer,a,b))
    terminals={}
    for pin,(x,y) in pad_sites.items():
        if pin not in endpoints:continue
        net=endpoints[pin]
        gx,gy=pos(x),pos(y)
        if not pin.startswith("U1."):
            terminals[pin]=(gx,gy,0)
            line(net,1,(x,y),(gx*STEP,gy*STEP))
            continue
        # Fan the 0.5 mm pitch package out before the free router uses the banks.
        # Alternate via distances keep neighboring vias spaced along the edge.
        n=int(pin.split(".")[1])-1
        dx,dy=[(-1,0),(0,-1),(1,0),(0,1)][n//36]
        span=9 if n%2 else 5
        tx,ty=gx+dx*span,gy+dy*span
        line(net,1,(x,y),(tx*STEP,ty*STEP))
        for d in range(span+1):
            for i,j in around:taken[0][gx+dx*d+i,gy+dy*d+j].add(net)
        vias.append((net,tx*STEP,ty*STEP))
        for i,j in via_clear:
            for l in (0,1):taken[l][tx+i,ty+j].add(net)
        terminals[pin]=(tx,ty,1)
    from random import Random
    order=sorted(nets)
    Random(seed).shuffle(order)
    for net in order:
        pins=nets[net]
        points=[terminals[p] for p in pins]
        tree={points.pop()}
        while points:
            distance,start,goal=min((abs(p[0]-q[0])+abs(p[1]-q[1])+(14 if p[2]!=q[2] else 0),p,q) for p in points for q in tree)
            points.remove(start)
            path=find(start,goal,net)
            tree.update(path)
            anchor=path[0]
            direction=None
            def emit(a,b):
                line(net,a[2]+1,(a[0]*STEP,a[1]*STEP),(b[0]*STEP,b[1]*STEP))
            for a,b in zip(path,path[1:]):
                dx,dy,dz=(b[i]-a[i] for i in range(3))
                if dz:
                    emit(anchor,a); anchor=b; direction=None
                    vias.append((net,a[0]*STEP,a[1]*STEP))
                    for i,j in via_clear:
                        for l in (0,1):taken[l][a[0]+i,a[1]+j].add(net)
                else:
                    if direction!=(dx,dy):emit(anchor,a);anchor=a;direction=(dx,dy)
            emit(anchor,path[-1])
            for x,y,l in path:
                for i,j in around:taken[l][x+i,y+j].add(net)
    return lines,vias
