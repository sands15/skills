#!/usr/bin/env python3
"""What does the sliced G-code really print?
Usage: python check_gcode.py plate_N.gcode [--expect-islands N] [--cell 1.5] [--at Z]

Reports
  - bed and nozzle temperature commands found (compare with the plate the user really has)
  - the first layer: how many separate islands it has and where they are (count them against the number of parts that
    should touch the bed: a missing island is a part that floats)
  - support: how many support segments, the lowest and highest z they are printed at, and how much of the FIRST layer is
    support (low, wide support on the bed is the kind that welds itself to the plate)
  - bridges over air: every layer whose bridge lines have nothing under them in the layers below. For each: the longest
    unsupported stretch (the real span), the strand cross-section (from E per mm: a flat ribbon at fine layers, a round
    strand with thick bridges), and how much solid is printed on top before sparse infill starts.
    "support: none" only says nothing holds the part up. It does not say a bridge holds. 2026-12-10: at 0.08 layers a
    0.032 mm2 ribbon over 23 mm pockets collapsed, with 0.16 mm solid on top, while the slicer showed no support.
  - --at Z: for a photo of a print in progress at about height Z: the features printed around Z, and the time and
    filament already spent and still to go at Z (what stopping now throws away).
Exit code 1 if --expect-islands does not match or a bridge is RISK (long span and thin strand).
Standard library only; reads Bambu Studio / OrcaSlicer G-code (relative or absolute E).

Bridge thresholds are provisional, from one failure (0.032 mm2 over 23 mm fell) and one survivor on this printer
(0.143 mm2 combined-infill strands over the same 23 mm stood, maybe helped by the debris under them). Add new cases to
references/calculations.md and adjust."""
import sys, re, math
args = [a for a in sys.argv[1:] if not a.startswith('--')]
def opt(n, d):
    return float(sys.argv[sys.argv.index(n) + 1]) if n in sys.argv else d
cell = opt('--cell', 1.5); expect = opt('--expect-islands', -1); at = opt('--at', None)
SPAN_LIST, SPAN_RISK, AREA_RISK, SOLID_MIN, SPAN_LONG = 5.0, 10.0, 0.06, 0.3, 30.0
BC, BELOW = 1.0, 5          # bridge support grid (mm) and how many layers below count as support
SOLID = lambda f: 'parse infill' not in f and f not in ('Custom', 'Skirt', 'Brim', '')
layer, feat, x, y, zc, lh = 0, '', None, None, 0.0, 0.2
first, temps = {}, {}
sup_n, sup_z, sup_first = 0, [], 0
fil_area, fil_dens, rel_e, last_e, total_g = math.pi * 0.875 ** 2, 1.24, True, 0.0, None
num = lambda s, c: (lambda m: float(m.group(1)) if m else None)(re.search(c + r'(-?\d*\.?\d+)', s))

below = []                  # occupancy cell sets of the last BELOW layers
cur_occ, cur_solid, cur_sparse, cur_bridge = set(), set(), set(), []
pending, bridges = [], []   # bridge records still collecting solid on top / all listed bridges
e_total, e_at, m73, m73_at, feats_near = 0.0, None, None, None, {}
z_closed = 0.0            # z of the last closed layer: layer step = z - z_closed (LAYER_HEIGHT comments vary per feature)

def cells(x0, y0, x1, y1):
    n = max(1, int(math.hypot(x1 - x0, y1 - y0) / (BC / 2)))
    return {(int((x0 + (x1 - x0) * i / n) // BC), int((y0 + (y1 - y0) * i / n) // BC)) for i in range(n + 1)}

def close_layer():
    global cur_occ, cur_solid, cur_sparse, cur_bridge, z_closed
    step = zc - z_closed if zc > z_closed + 1e-6 else lh
    z_closed = zc
    for r in pending:                                   # what is printed on top of earlier bridges
        if not r['open']: continue
        B = r['B']; fs = len(B & cur_solid) / len(B); fp = len(B & cur_sparse) / len(B)
        if fs >= 0.5:
            r['solid'] += step
            if r['solid'] >= 1.0: r['open'] = False; r['then'] = 'solid'
        elif fp > 0.2 or fs > 0 or r['solid'] > 0:
            r['open'] = False; r['then'] = 'sparse infill' if fp > 0.2 else 'other'
    if cur_bridge:
        U = set().union(*below) if below else set()
        run_max, B, e, L = 0.0, set(), 0.0, 0.0
        for (x0, y0, x1, y1, de) in cur_bridge:
            d = math.hypot(x1 - x0, y1 - y0); e += de; L += d
            n = max(1, int(d / 0.25)); run = 0.0
            for i in range(n + 1):
                k = (int((x0 + (x1 - x0) * i / n) // BC), int((y0 + (y1 - y0) * i / n) // BC))
                if k in U: run = 0.0
                else:
                    run += d / n; B.add(k); run_max = max(run_max, run)
        if run_max >= SPAN_LIST and L > 0:
            r = dict(z=zc, lh=step, area=e / L * fil_area, span=run_max, B=B, solid=0.0, open=True, then='end of file')
            pending.append(r); bridges.append(r)
    below.append(cur_occ)
    if len(below) > BELOW: below.pop(0)
    cur_occ, cur_solid, cur_sparse, cur_bridge = set(), set(), set(), []

for line in open(args[0], encoding='utf-8', errors='ignore'):
    if line.startswith('; CHANGE_LAYER') or line.startswith(';LAYER_CHANGE'):
        close_layer(); layer += 1; continue
    if line.startswith('; FEATURE:') or line.startswith(';TYPE:'): feat = line.split(':', 1)[1].strip(); continue
    if line.startswith('; Z_HEIGHT:') or line.startswith(';Z:'):
        try: zc = float(line.split(':', 1)[1])
        except ValueError: pass
        if at is not None and e_at is None and zc >= at: e_at, m73_at = e_total, m73
        continue
    if line.startswith('; LAYER_HEIGHT:') or line.startswith(';HEIGHT:'):
        try: lh = float(line.split(':', 1)[1])
        except ValueError: pass
        continue
    if line.startswith('; total filament weight [g]'):
        try: total_g = float(line.split(':', 1)[1])
        except ValueError: pass
        continue
    if line.startswith('; filament_diameter') or line.startswith('; filament_density'):
        try:
            v = float(line.split('=', 1)[1].split(',')[0])
            if 'diameter' in line: fil_area = math.pi * (v / 2) ** 2
            else: fil_dens = v
        except (ValueError, IndexError): pass
        continue
    c = line.split(';', 1)[0]
    if c.startswith('M82'): rel_e = False; continue
    if c.startswith('M83'): rel_e = True; continue
    if c.startswith('G92'):
        v = num(c, 'E')
        if v is not None: last_e = v
        continue
    m = re.match(r'M73 P(\d+) R(\d+)', c)
    if m: m73 = (int(m.group(1)), int(m.group(2))); continue
    m = re.match(r'(M140|M190|M104|M109)\b', c)
    if m:
        s = num(c, 'S')
        if s: temps.setdefault(m.group(1), set()).add(s)
        continue
    if not (c.startswith('G1') or c.startswith('G0') or c.startswith('G2') or c.startswith('G3')): continue
    nx, ny, e = num(c, 'X'), num(c, 'Y'), num(c, 'E')
    if e is not None and not rel_e: e, last_e = e - last_e, e
    px, py = x, y
    if nx is not None: x = nx
    if ny is not None: y = ny
    if layer < 1 or e is None or e <= 0 or px is None or x is None or y is None or (nx is None and ny is None): continue
    e_total += e
    if at is not None and at - 0.3 <= zc <= at + 0.6: feats_near.setdefault(zc, {}).setdefault(feat, 0.0); feats_near[zc][feat] += e
    if feat not in ('Custom', 'Skirt', 'Brim'):
        ks = cells(px, py, x, y); cur_occ |= ks
        (cur_sparse if not SOLID(feat) else cur_solid).update(ks)
        if 'ridge' in feat: cur_bridge.append((px, py, x, y, e))
    is_sup = 'upport' in feat
    if is_sup: sup_n += 1; sup_z.append(zc)
    if layer == 1 and feat not in ('Custom', 'Skirt', 'Brim'):
        n = max(1, int(max(abs(x - px), abs(y - py)) / (cell / 2)))
        for i in range(n + 1):
            k = (int((px + (x - px) * i / n) // cell), int((py + (y - py) * i / n) // cell))
            first[k] = first.get(k, False) or is_sup
        if is_sup: sup_first += 1
close_layer()

print('temperatures: bed %s, nozzle %s' % (sorted(temps.get('M140', set()) | temps.get('M190', set())), sorted(temps.get('M104', set()) | temps.get('M109', set()))))
seen, islands = set(), []
for k in first:
    if k in seen: continue
    st, cs = [k], []
    seen.add(k)
    while st:
        a = st.pop(); cs.append(a)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                b = (a[0] + dx, a[1] + dy)
                if b in first and b not in seen: seen.add(b); st.append(b)
    islands.append(cs)
islands.sort(key=lambda cs: (min(c[1] for c in cs), min(c[0] for c in cs)))
print('first layer: %d island(s)' % len(islands))
for cs in islands:
    xs = [c[0] for c in cs]; ys = [c[1] for c in cs]
    print('   x %6.1f..%6.1f  y %6.1f..%6.1f  about %5.0f mm2%s' % (min(xs) * cell, (max(xs) + 1) * cell, min(ys) * cell, (max(ys) + 1) * cell, len(cs) * cell * cell,
          '   (support only)' if all(first[c] for c in cs) else ('   (part + support)' if any(first[c] for c in cs) else '')))
if sup_n: print('support: %d segments, z %.2f..%.2f, %d of them in the first layer' % (sup_n, min(sup_z), max(sup_z), sup_first))
else: print('support: none')

risk = 0
print('bridges over air (unsupported stretch >= %.0f mm): %d layer(s)' % (SPAN_LIST, len(bridges)))
for r in bridges[:40]:
    shape = 'round, thick bridge' if r['area'] >= 0.10 else 'flat, about %.2f thick' % (r['area'] / 0.42)
    v = []
    if r['span'] >= SPAN_RISK and r['area'] < AREA_RISK: v.append('RISK thin strand over a long span'); risk += 1
    if r['span'] >= SPAN_RISK and r['solid'] < SOLID_MIN and r['then'] != 'end of file': v.append('WARN only %.2f mm solid on top' % r['solid'])
    if r['span'] >= SPAN_LONG: v.append('LONG span: coupon first')
    print('   z %6.2f  layer %.2f  strand %.3f mm2 (%s)  span %5.1f mm  solid on top %.2f mm then %s  %s' % (
        r['z'], r['lh'], r['area'], shape, r['span'], r['solid'], r['then'], ' | '.join(v) or 'ok'))
if len(bridges) > 40: print('   ... %d more' % (len(bridges) - 40))
if risk:
    print('fix: per object thick_bridges = 1 (round strand about 0.126 mm2 for a 0.4 nozzle) and enough solid above the bridge'
          ' (bottom_shell_layers or bottom_shell_thickness, >= 0.4 mm); or print that height at a thicker layer; long spans: coupon first')
if at is not None:
    print('at z %.2f:' % at)
    if m73_at: print('   progress %d %%, %d min still to go at that height' % m73_at)
    if e_at is not None:
        g_all = total_g or e_total * fil_area * fil_dens / 1000
        print('   filament used up to there about %.0f g of %.0f g' % (g_all * e_at / e_total, g_all))
    for z in sorted(feats_near):
        print('   %6.2f  ' % z + '  '.join('%s:%.0f' % (k, v) for k, v in sorted(feats_near[z].items(), key=lambda kv: -kv[1])))
if expect >= 0 and len(islands) != int(expect):
    print('MISMATCH: expected %d island(s)' % int(expect)); sys.exit(1)
if risk: sys.exit(1)
