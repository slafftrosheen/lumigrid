"""P40 first-order DC screening. Run in KiCad Python with numpy, scipy, opencv available.
Rasterize actual filled copper. Remove isolated cells. Approximate the via barrels
as lumped conductors and contacts as equipotential annuli. See README for limits.
"""
import math
from pathlib import Path
import json
import pcbnew as k
import numpy as np
import cv2
from scipy import sparse
from scipy.sparse.linalg import spsolve
from scipy.sparse.csgraph import connected_components

folder = Path(__file__).resolve().parent / 'P40'
board = k.LoadBoard(str(folder/'P40.kicad_pcb'))
layers = [k.F_Cu, k.In1_Cu, k.In2_Cu, k.B_Cu]
rho = .022  # ohm mm^2/m, warm copper assumption
thickness = .070  # mm per layer
barrel = .020
amps = 40
nets = ['/GND', '/DRAIN']


def simulate(pitch, hot_factor):
    height, width = round(48/pitch)+1, round(50/pitch)+1
    grid = np.zeros((4, height, width), np.uint8)

    def xy(p):
        return round(p.x/1e6/pitch), round(p.y/1e6/pitch)

    def fill(g, poly, value):
        for i in range(poly.OutlineCount()):
            c = poly.COutline(i)
            pts = np.array([xy(c.CPoint(j)) for j in range(c.PointCount())], np.int32)
            cv2.fillPoly(g, [pts], value)

    def draw(g, obj, layer, value):
        shape = k.SHAPE_POLY_SET()
        obj.TransformShapeToPolygon(shape, layer, 0, 5000, k.ERROR_OUTSIDE)
        fill(g, shape, value)

    for z in board.Zones():
        if z.GetNetname() not in nets:
            continue
        j = layers.index(z.GetLayer())
        fill(grid[j], z.GetFilledPolysList(layers[j]), 1+nets.index(z.GetNetname()))
    vias = []
    for t in board.GetTracks():
        if t.GetNetname() not in nets:
            continue
        idx = 1+nets.index(t.GetNetname())
        if isinstance(t, k.PCB_VIA):
            x, y = xy(t.GetPosition())
            vias.append((x, y, t.GetDrillValue()/1e6, idx))
            grid[:, y, x] = idx
        else:
            layer = t.GetLayer()
            draw(grid[layers.index(layer)], t, layer, idx)

    # Centralize each terminal footprint on one ideal node. Only the exposed
    # outer copper on top makes contact with the ring lug.
    terminals = {}
    holes = []
    for f in board.GetFootprints():
        ref = f.GetReference()
        for p in f.Pads():
            if p.GetNetname() not in nets:
                continue
            idx = 1+nets.index(p.GetNetname())
            for j, layer in enumerate(layers):
                if p.IsOnLayer(layer):
                    draw(grid[j], p, layer, idx)
            if ref.startswith('Q') or ref in ['J1','J2']:
                key = ref + p.GetNetname()
                g = terminals.setdefault(key, np.zeros((height,width),np.uint8))
                draw(g,p,k.F_Cu,idx)
            if ref in ['J1','J2']:
                x,y = xy(p.GetPosition())
                holes.append((x,y,p.GetDrillSize().x/1e6,idx))
    yy,xx=np.indices((height,width))
    for x,y,d,idx in holes:
        grid[:,(xx-x)**2+(yy-y)**2 < (d/(2*pitch))**2] = 0

    # Ignore spreading through the stud barrel to avoid assuming a perfect
    # bond from every internal layer to the lug. Via conductance applied below.
    nodes=np.arange(grid.size,dtype=np.int32).reshape(grid.shape)
    pins={}
    for key,g in terminals.items():
        mask=(g!=0)&(g==grid[0])
        assert mask.any(),key
        pins[key]=nodes[0,mask][0]
        nodes[0,mask]=pins[key]
    edges=[]
    for axis in (1,2):
        a,b=[slice(None)]*3,[slice(None)]*3
        a[axis],b[axis]=slice(None,-1),slice(1,None)
        a,b=tuple(a),tuple(b)
        mask=(grid[a]>0)&(grid[a]==grid[b])&(nodes[a]!=nodes[b])
        edges.append((nodes[a][mask],nodes[b][mask],np.full(mask.sum(),1000*thickness/rho)))
    def join(a,b,resistance):
        edges.append(([a],[b],[1/resistance]))
    for x,y,d,idx in vias:
        for j,depth in enumerate((.27,.97,.27)):
            if grid[j,y,x]==grid[j+1,y,x]==idx:
                join(nodes[j,y,x],nodes[j+1,y,x],rho*depth/1000/(math.pi*d*barrel))
    fet_r=.0033*hot_factor
    for i in range(1,5):
        join(pins[f'Q{i}/DRAIN'],pins[f'Q{i}/GND'],fet_r)
    a,b,g=[np.concatenate(col) for col in zip(*edges)]
    graph=sparse.coo_matrix((g,(a,b)),shape=(grid.size,grid.size)).tocsr()
    graph=graph+graph.T
    start,stop=pins['J1/DRAIN'],pins['J2/GND']
    _,labels=connected_components(graph,directed=False)
    assert all(labels[j]==labels[start] for j in pins.values())
    unknown=np.flatnonzero((labels==labels[start])&(np.arange(grid.size)!=stop))
    lap=sparse.diags(graph.sum(axis=1).A1)-graph
    V=np.zeros(grid.size)
    V[unknown]=spsolve(lap[unknown][:,unknown],(unknown==start)*amps)
    currents=[(V[pins[f'Q{i}/DRAIN']]-V[pins[f'Q{i}/GND']])/fet_r for i in range(1,5)]
    assert abs(sum(currents)-amps)<.01
    loss=V[start]*amps
    fets=sum(i*i*fet_r for i in currents)
    return dict(pitch_mm=pitch,hot_factor=hot_factor,branch_A=[round(v,3) for v in currents],
                drop_mV=round(V[start]*1000,3),fet_W=round(fets,3),pcb_W=round(loss-fets,3),
                loss_W=round(loss,3))


if __name__=='__main__':
    rows=[]
    for pitch in [.4,.25,.20]:
        row=simulate(pitch,2)
        print(row,flush=True)
        rows.append(row)
    (folder/'verification/dc.json').write_text(json.dumps(rows,indent=2)+'\n')
