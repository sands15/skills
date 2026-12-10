#!/usr/bin/env python3
"""Small test pieces that answer one fit question in a few minutes of printing. Needs manifold3d and numpy.

  python make_coupon.py holes   out.stl --values 1.9 2.0 2.1 2.2 2.3 --thickness 2.3 [--axis horizontal]
  python make_coupon.py slots   out.stl --values 3.6 3.8 4.0 4.2 4.4 --thickness 3 --depth 2.5
  python make_coupon.py captive out.stl --values 0.15 0.2 0.3 0.4 --thickness 3 [--radius 4]
  python make_coupon.py joint   out.stl --values 0.2 0.3 0.4 --layer 1.1 --thickness 2.3 [--post 3.0 --radial 0.3]
  python make_coupon.py bridge  out.stl --values 10 15 20 25 --depth 2 --thickness 6 [--length 20]

holes    a strip with one hole per diameter. --thickness = the wall the real hole is in (a thin wall gives a different fit
         than a thick block). --axis horizontal stands the strip on edge, for holes whose axis lies flat in the real part.
slots    one blind slot per width, for a tab, a hook head or a magnet that is pushed in.
captive  one loose disc per radial gap, printed inside its ring (45 degree double cone, no support): which gap comes free?
joint    one printed-in-place pivot per vertical gap: a tab with a flared post, and an eye printed over it across the gap.
         This is the layer-over-air gap of a print-in-place hinge; --layer is the height where the gap sits.
bridge   one pocket per span, cut up from the bed face (--depth deep, --length long), 3 mm ribs between: the ceiling of each
         pocket is a bridge of that span. Slice it with the SAME layer height and per-object settings as the real part
         (a 0.08 layer bridge is a 0.08 thick ribbon unless thick_bridges is on), then look into the pockets from below.
         --thickness is the whole height: leave room above the ceiling for the sparse infill the real part has there.
Values go up from the end marked with a cut corner. Print with the SAME material, layer height, plate and orientation as
the real part, otherwise the answer does not carry over."""
import sys, struct, numpy as np, manifold3d as m3d
kind, out = sys.argv[1], sys.argv[2]
def opt(n, d=None):
    return float(sys.argv[sys.argv.index(n) + 1]) if n in sys.argv else d
i = sys.argv.index('--values'); vals = []
for s in sys.argv[i + 1:]:
    if s.startswith('--'): break
    vals.append(float(s))
T = opt('--thickness', 2.3)
box = lambda x0, x1, y0, y1, z0, z1: m3d.Manifold.cube((x1 - x0, y1 - y0, z1 - z0)).translate((x0, y0, z0))
cyl = lambda x, y, r, z0, z1, r2=None: m3d.Manifold.cylinder(z1 - z0, r, r if r2 is None else r2, 64).translate((x, y, z0))
if kind == 'holes':
    P = max(vals) + 5.0; W = max(vals) + 6.0
    m = box(0, P * len(vals), 0, W, 0, T) - box(-1, 1.5, -1, 1.5, -1, T + 1)
    for k, d in enumerate(vals): m = m - cyl(P * (k + 0.5), W / 2, d / 2, -1, T + 1)
    if '--axis' in sys.argv and sys.argv[sys.argv.index('--axis') + 1].startswith('h'):
        m = (m + box(0, P * len(vals), -3.0, 0, 0, 6.0)).rotate((90.0, 0, 0))       # stand on edge, with a foot
elif kind == 'slots':
    D = opt('--depth', 2.5); P = max(vals) + 5.0; L = 10.0
    m = box(0, P * len(vals), 0, L + 6, 0, T + D) - box(-1, 1.5, -1, 1.5, -1, T + D + 1)
    for k, w in enumerate(vals): m = m - box(P * (k + 0.5) - w / 2, P * (k + 0.5) + w / 2, 3, 3 + L, T, T + D + 1)
elif kind == 'captive':
    R = opt('--radius', 4.0); P = 2 * (R + T / 2 + max(vals)) + 4.0
    m = box(0, P * len(vals), 0, P, 0, T) - box(-1, 1.5, -1, 1.5, -1, T + 1)
    for k, g in enumerate(vals):
        x, y = P * (k + 0.5), P / 2
        dbl = lambda e: cyl(x, y, R + e, 0, T / 2, R + e + T / 2) + cyl(x, y, R + e + T / 2, T / 2, T, R + e)
        m = (m - dbl(g).translate((0, 0, -0.001)).scale((1, 1, 1.001))) + (dbl(0.0) - cyl(x, y, 1.2, -1, T + 1))
elif kind == 'joint':
    LAY = opt('--layer', 1.1); PR = opt('--post', 3.0) / 2; RG = opt('--radial', 0.3); W = 2 * PR + 3.0; P = W + 4.0
    m = m3d.Manifold()
    def post(x, y, e):
        z1 = T if e == 0 else T + 1
        q = cyl(x, y, PR + e, (LAY - 0.02 if e == 0 else -1), T - 0.58) + cyl(x, y, PR + e, T - 0.6, T, PR + e + 0.6)
        return q + (cyl(x, y, PR + e + 0.6, T - 0.001, z1) if e else m3d.Manifold())
    for k, g in enumerate(vals):
        y = P * k
        tab = box(0, 14, y, y + W, 0, LAY) + post(9.0, y + W / 2, 0.0)
        eye = box(4, 30, y, y + W, LAY + g, T) + box(15.5, 30, y, y + W, 0, T)
        m = m + tab + (eye - post(9.0, y + W / 2, RG))
    m = m - box(-1, 1.5, -1, 1.5, -1, T + 1)
elif kind == 'bridge':
    D = opt('--depth', 2.0); L = opt('--length', 20.0); RB = 3.0; RIM = 4.0
    X = RIM * 2 + sum(vals) + RB * (len(vals) - 1)
    m = box(0, X, 0, L + 2 * RIM, 0, T) - box(-1, 1.5, -1, 1.5, -1, T + 1)
    x = RIM
    for w in vals: m = m - box(x, x + w, RIM, RIM + L, -1, D); x += w + RB
else:
    sys.exit('kind must be holes, slots, captive, joint or bridge')
bb = np.array(m.bounding_box()); m = m.translate((-bb[0], -bb[1], -bb[2]))
me = m.to_mesh(); V = np.asarray(me.vert_properties)[:, :3].astype(float); F = np.asarray(me.tri_verts)
with open(out, 'wb') as f:
    f.write(b'coupon'.ljust(80, b' ')); f.write(struct.pack('<I', len(F)))
    for t in F:
        a, b, c = V[t]; n = np.cross(b - a, c - a); n = n / (np.linalg.norm(n) or 1)
        f.write(struct.pack('<12fH', *n, *a, *b, *c, 0))
bb = np.array(m.bounding_box())
print('%s coupon: %.1f x %.1f x %.1f mm, %d separate bodies, values %s from the cut corner' % (kind, bb[3], bb[4], bb[5], len(m.decompose()), vals))
print('wrote', out)
