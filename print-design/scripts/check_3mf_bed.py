#!/usr/bin/env python3
"""Is every part in a 3mf sitting on the bed?  Usage: python check_3mf_bed.py file.3mf [--tol 0.02]

Prints, per plate and object, the lowest and highest z of every component after all transforms, and flags
  FLOATING  lowest z above the bed (its first layer will be missing or printed in the air)
  SUNK      lowest z below the bed (the slicer cuts that part off)
  WARNING   (not counted as a problem) a mesh used by 2+ components whose bounding box is not centred on its own origin: Bambu Studio re-centres
             meshes when it saves a project and has left copies 0.2 mm above the bed that way. Centre the mesh in the generator.
Exit code 1 if anything is flagged. Standard library only. Run it on the file the user will open, and again on a copy that
went through the slicer (the --export-3mf output), because the slicer can move things."""
import sys, zipfile, re
import xml.etree.ElementTree as ET
CORE = '{http://schemas.microsoft.com/3dmanufacturing/core/2015/02}'
PROD = '{http://schemas.microsoft.com/3dmanufacturing/production/2015/06}'


def mat(s):
    if not s: return [1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0]
    return [float(x) for x in s.split()]


def mul(a, b):      # apply b first, then a (3mf row-vector 4x3 matrices)
    r = [0.0] * 12
    for i in range(4):
        for j in range(3):
            r[i * 3 + j] = sum(b[i * 3 + k] * a[k * 3 + j] for k in range(3)) + (a[9 + j] if i == 3 else 0.0)
    return r


def main():
    try: sys.stdout.reconfigure(encoding='utf-8')
    except Exception: pass
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    tol = float(sys.argv[sys.argv.index('--tol') + 1]) if '--tol' in sys.argv else 0.02
    z = zipfile.ZipFile(args[0])
    meshes, comps = {}, {}
    for fn in z.namelist():
        if not fn.endswith('.model'): continue
        key = fn.lstrip('/')
        for o in ET.fromstring(z.read(fn)).iter(CORE + 'object'):
            me = o.find(CORE + 'mesh')
            if me is not None:
                meshes[(key, o.get('id'))] = [(float(v.get('x')), float(v.get('y')), float(v.get('z'))) for v in me.find(CORE + 'vertices')]
            cs = o.find(CORE + 'components')
            if cs is not None:
                comps[(key, o.get('id'))] = [((c.get(PROD + 'path') or key).lstrip('/'), c.get('objectid'), mat(c.get('transform'))) for c in cs]
    root_name = next(n for n in z.namelist() if n.lower().endswith('3dmodel.model') and n.count('/') == 1).lstrip('/')
    root = ET.fromstring(z.read(root_name))
    names, plate_of = {}, {}
    if 'Metadata/model_settings.config' in z.namelist():
        cfg = z.read('Metadata/model_settings.config').decode('utf-8', 'replace')
        names = dict(re.findall(r'<object id="(\d+)">\s*<metadata key="name" value="([^"]*)"', cfg))
        for pl in re.findall(r'<plate>(.*?)</plate>', cfg, re.S):
            pid = re.search(r'key="plater_id" value="(\d+)"', pl)
            for oid in re.findall(r'key="object_id" value="(\d+)"', pl):
                plate_of[oid] = pid.group(1) if pid else '?'
    bad, use = 0, {}
    rows = []
    for it in root.iter(CORE + 'item'):
        oid = it.get('objectid'); M = mat(it.get('transform'))
        stack = [((root_name, oid), M)]
        while stack:
            key, T = stack.pop()
            if key in comps:
                for p, cid, ct in comps[key]:
                    stack.append(((p, cid), mul(T, ct)))
            elif key in meshes:
                V = meshes[key]; use[key] = use.get(key, 0) + 1
                zs = [x * T[2] + y * T[5] + zz * T[8] + T[11] for x, y, zz in V]
                rows.append((plate_of.get(oid, '?'), oid, names.get(oid, ''), key[1], min(zs), max(zs)))
    for pl, oid, nm, cid, z0, z1 in sorted(rows, key=lambda r: (r[0].zfill(4), int(r[1]))):
        flag = ''
        if z0 > tol: flag = '   <-- FLOATING %.3f mm' % z0; bad += 1
        elif z0 < -tol: flag = '   <-- SUNK %.3f mm' % -z0; bad += 1
        print('plate %-2s object %-4s part %-4s z %8.3f .. %8.3f  %s%s' % (pl, oid, cid, z0, z1, nm[:40], flag))
    for key, n in use.items():
        if n < 2: continue
        V = meshes[key]
        off = [(min(v[i] for v in V) + max(v[i] for v in V)) / 2 for i in range(3)]
        if max(abs(c) for c in off) > 0.01:
            print('WARNING off-centre mesh %s (used %d times): bounding-box centre at %.3f %.3f %.3f -- centre it, or re-check after a save in the slicer' % ((key[1], n) + tuple(off)))
    print('%d part(s) checked, %d problem(s)' % (len(rows), bad))
    sys.exit(1 if bad else 0)


main()
