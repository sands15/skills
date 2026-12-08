#!/usr/bin/env python3
"""Does a four-bar linkage keep its leverage over the whole travel?  Standard library only.

  python fourbar_sweep.py --A x y --B x y --D x y --C x y --sweep 0 103 [--step 1] [--min-deg 20]

A = fixed pivot of the driving crank, B = its moving pin (start position), D = fixed pivot of the follower link,
C = the follower's moving pin (start position). The part between B and C (a tray, a coupler) is rigid.
--sweep is the crank rotation in degrees, counter-clockwise positive, from the start position.

For every step it solves the position and prints the transmission angle (between the coupler B-C and the follower D-C)
and the lever arm the coupler force has about D. Near 0 or 180 degrees the follower gets no support from the coupler:
the mechanism can flip to its other branch and anything resting on it drops. A parallelogram always has such a point
where the crank lines up with the line A-D. Exit code 1 if the transmission angle goes under --min-deg (default 20)."""
import sys, math


def arg(n, k, d=None):
    if n not in sys.argv: return d
    i = sys.argv.index(n); return [float(v) for v in sys.argv[i + 1:i + 1 + k]]


A, B0, D, C0 = arg('--A', 2), arg('--B', 2), arg('--D', 2), arg('--C', 2)
s0, s1 = arg('--sweep', 2); step = arg('--step', 1, [1.0])[0]; mind = arg('--min-deg', 1, [20.0])[0]
r = math.dist(A, B0); bc = math.dist(B0, C0); dc = math.dist(D, C0)
a0 = math.atan2(B0[1] - A[1], B0[0] - A[0])
prev = C0; worst = (999.0, 0.0); rows = []; broke = None
n = int(round(abs(s1 - s0) / step)); sg = 1 if s1 >= s0 else -1
for i in range(n + 1):
    t = s0 + sg * i * step
    B = (A[0] + r * math.cos(a0 + math.radians(t)), A[1] + r * math.sin(a0 + math.radians(t)))
    d = math.dist(B, D)
    if d > bc + dc + 1e-9 or d < abs(bc - dc) - 1e-9 or d == 0:
        broke = t; break
    a = (bc * bc - dc * dc + d * d) / (2 * d); h = math.sqrt(max(0.0, bc * bc - a * a))
    ex, ey = (D[0] - B[0]) / d, (D[1] - B[1]) / d
    px, py = B[0] + a * ex, B[1] + a * ey
    c1, c2 = (px - h * ey, py + h * ex), (px + h * ey, py - h * ex)
    C = c1 if math.dist(c1, prev) <= math.dist(c2, prev) else c2
    v1 = (B[0] - C[0], B[1] - C[1]); v2 = (D[0] - C[0], D[1] - C[1])
    cr = v1[0] * v2[1] - v1[1] * v2[0]; dt = v1[0] * v2[0] + v1[1] * v2[1]
    mu = abs(math.degrees(math.atan2(cr, dt))); eff = min(mu, 180.0 - mu)
    arm = abs(cr) / bc
    w1 = (C[0] - B[0], C[1] - B[1]); w0 = (C0[0] - B0[0], C0[1] - B0[1])
    tilt = math.degrees(math.atan2(w0[0] * w1[1] - w0[1] * w1[0], w0[0] * w1[0] + w0[1] * w1[1]))
    rows.append((t, eff, arm, tilt, C))
    if eff < worst[0]: worst = (eff, t)
    prev = C
para = abs(r - dc) < 0.05 * r and abs(bc - math.dist(A, D)) < 0.05 * bc
print('crank %.2f, coupler B-C %.2f, follower D-C %.2f, ground A-D %.2f%s' % (r, bc, dc, math.dist(A, D), '   (parallelogram)' if para else ''))
print(' crank deg  transmission deg  lever arm about D  coupler tilt deg   C position')
for t, eff, arm, tilt, C in rows:
    if abs(t - round(t / 10.0) * 10.0) < 1e-6 or (t, eff) == (worst[1], worst[0]) or t == rows[-1][0]:
        print(' %8.1f  %15.1f  %17.2f  %16.2f   (%.1f, %.1f)%s' % (t, eff, arm, tilt, C[0], C[1], '   <-- NO SUPPORT' if eff < mind else ''))
if broke is not None: print('the linkage cannot reach crank angle %.1f (it locks before that)' % broke)
lo = [x[0] for x in rows if x[1] < mind]
print('worst transmission angle %.1f deg at crank %.1f deg; coupler tilt over the travel %.2f .. %.2f deg' % (worst[0], worst[1], min(x[3] for x in rows), max(x[3] for x in rows)))
if lo: print('under %.0f deg from crank %.1f to %.1f deg' % (mind, min(lo), max(lo)))
bad = bool(lo) or broke is not None
print('VERDICT: %s' % ('FAIL - the follower gets no support there. Add a second support path that is out of phase (a coupling rod, a second link) or move the pivots.' if bad else 'ok on paper'))
sys.exit(1 if bad else 0)
