#!/usr/bin/env python3
"""What does the sliced G-code really print?  Usage: python check_gcode.py plate_N.gcode [--expect-islands N] [--cell 1.5]

Reports
  - bed and nozzle temperature commands found (compare with the plate the user really has)
  - the first layer: how many separate islands it has and where they are (count them against the number of parts that
    should touch the bed: a missing island is a part that floats)
  - support: how many support segments, the lowest and highest z they are printed at, and how much of the FIRST layer is
    support (low, wide support on the bed is the kind that welds itself to the plate)
Exit code 1 if --expect-islands is given and does not match. Standard library only; reads Bambu Studio / OrcaSlicer G-code."""
import sys, re
args = [a for a in sys.argv[1:] if not a.startswith('--')]
def opt(n, d):
    return float(sys.argv[sys.argv.index(n) + 1]) if n in sys.argv else d
cell = opt('--cell', 1.5); expect = opt('--expect-islands', -1)
layer, feat, x, y, zc = 0, '', None, None, 0.0
first, temps = {}, {}
sup_n, sup_z, sup_first = 0, [], 0
num = lambda s, c: (lambda m: float(m.group(1)) if m else None)(re.search(c + r'(-?\d*\.?\d+)', s))
for line in open(args[0], encoding='utf-8', errors='ignore'):
    if line.startswith('; CHANGE_LAYER') or line.startswith(';LAYER_CHANGE'): layer += 1; continue
    if line.startswith('; FEATURE:') or line.startswith(';TYPE:'): feat = line.split(':', 1)[1].strip(); continue
    if line.startswith('; Z_HEIGHT:') or line.startswith(';Z:'):
        try: zc = float(line.split(':', 1)[1])
        except ValueError: pass
        continue
    c = line.split(';', 1)[0]
    m = re.match(r'(M140|M190|M104|M109)\b', c)
    if m:
        s = num(c, 'S')
        if s: temps.setdefault(m.group(1), set()).add(s)
        continue
    if not (c.startswith('G1') or c.startswith('G0') or c.startswith('G2') or c.startswith('G3')): continue
    nx, ny, e = num(c, 'X'), num(c, 'Y'), num(c, 'E')
    px, py = x, y
    if nx is not None: x = nx
    if ny is not None: y = ny
    if layer < 1 or e is None or e <= 0 or px is None or x is None or y is None or (nx is None and ny is None): continue
    is_sup = 'upport' in feat
    if is_sup: sup_n += 1; sup_z.append(zc)
    if layer == 1 and feat not in ('Custom', 'Skirt', 'Brim'):
        n = max(1, int(max(abs(x - px), abs(y - py)) / (cell / 2)))
        for i in range(n + 1):
            k = (int((px + (x - px) * i / n) // cell), int((py + (y - py) * i / n) // cell))
            first[k] = first.get(k, False) or is_sup
        if is_sup: sup_first += 1
print('temperatures: bed %s, nozzle %s' % (sorted(temps.get('M140', set()) | temps.get('M190', set())), sorted(temps.get('M104', set()) | temps.get('M109', set()))))
seen, islands = set(), []
for k in first:
    if k in seen: continue
    st, cells = [k], []
    seen.add(k)
    while st:
        a = st.pop(); cells.append(a)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                b = (a[0] + dx, a[1] + dy)
                if b in first and b not in seen: seen.add(b); st.append(b)
    islands.append(cells)
islands.sort(key=lambda cs: (min(c[1] for c in cs), min(c[0] for c in cs)))
print('first layer: %d island(s)' % len(islands))
for cs in islands:
    xs = [c[0] for c in cs]; ys = [c[1] for c in cs]
    print('   x %6.1f..%6.1f  y %6.1f..%6.1f  about %5.0f mm2%s' % (min(xs) * cell, (max(xs) + 1) * cell, min(ys) * cell, (max(ys) + 1) * cell, len(cs) * cell * cell,
          '   (support only)' if all(first[c] for c in cs) else ('   (part + support)' if any(first[c] for c in cs) else '')))
if sup_n: print('support: %d segments, z %.2f..%.2f, %d of them in the first layer' % (sup_n, min(sup_z), max(sup_z), sup_first))
else: print('support: none')
if expect >= 0 and len(islands) != int(expect):
    print('MISMATCH: expected %d island(s)' % int(expect)); sys.exit(1)
