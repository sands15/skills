#!/usr/bin/env python3
"""What did an edit really change?  Compares two versions of a model, object by object. Needs manifold3d and numpy.

  python mesh_diff.py old.3mf new.3mf            (objects are matched by name; each object's parts are merged)
  python mesh_diff.py old.stl new.stl
  python mesh_diff.py a.stl b.stl --measure      (no comparison: just size, volume and whether each mesh is a closed solid)
  python mesh_diff.py source.stl mine.stl --move -91.27 0 45.5 --zone -221 -5.6 -7.75 8.9 5.9 91
                                                 (a feature copied from a source model: move the source into your frame,
                                                  compare only inside the box the mating part sweeps through, e.g. the laptop
                                                  and its feet sliding into a slot; every piece where YOUR model is solid but
                                                  the source is open is listed: that is where the mating part can hit;
                                                  pieces where YOURS is open but the source is solid are listed too: check each
                                                  is a cut you meant, a leftover of an earlier approximation shows up there)

For every object it prints the volume before and after, how much material was added and removed and WHERE (bounding box of
the added / removed material, in the object's own coordinates). Use it after modifying an existing model to prove that only
the intended place changed, and before combining two models to see their real sizes. Objects that exist in only one file are
listed. A mesh that is not a closed solid cannot be compared: repair it first, the slicer may also misread it."""
import sys, zipfile, re, struct, numpy as np, manifold3d as m3d
import xml.etree.ElementTree as ET
CORE = '{http://schemas.microsoft.com/3dmanufacturing/core/2015/02}'
PROD = '{http://schemas.microsoft.com/3dmanufacturing/production/2015/06}'


def weld(V, T):
    V = np.round(np.asarray(V, float), 5); u, inv = np.unique(V, axis=0, return_inverse=True)
    T = inv.reshape(-1)[np.asarray(T)]; T = T[(T[:, 0] != T[:, 1]) & (T[:, 1] != T[:, 2]) & (T[:, 0] != T[:, 2])]
    return u, T


def solid(V, T):
    V, T = weld(V, T)
    m = m3d.Manifold(m3d.Mesh(vert_properties=np.asarray(V, np.float32), tri_verts=np.asarray(T, np.uint32)))
    return m if m.status() == m3d.Error.NoError and m.volume() > 0 else None


def load_stl(fn):
    b = open(fn, 'rb').read()
    n = struct.unpack('<I', b[80:84])[0] if len(b) >= 84 else -1
    if len(b) == 84 + 50 * n:
        a = np.frombuffer(b, dtype=np.dtype([('n', '<3f4'), ('v', '<9f4'), ('a', '<u2')]), count=n, offset=84)
        V = a['v'].reshape(-1, 3)
    else:
        V = np.array([[float(x) for x in m] for m in re.findall(r'vertex\s+(\S+)\s+(\S+)\s+(\S+)', b.decode('ascii', 'ignore'))])
    return {fn.replace('\\', '/').split('/')[-1]: [(V, np.arange(len(V)).reshape(-1, 3))]}


def mat(s):
    M = np.eye(4)
    if s:
        a = np.array([float(x) for x in s.split()]).reshape(4, 3); M[:3, :3] = a[:3].T; M[:3, 3] = a[3]
    return M


def load_3mf(fn):
    z = zipfile.ZipFile(fn); meshes, comps = {}, {}
    for f in z.namelist():
        if not f.endswith('.model'): continue
        key = f.lstrip('/')
        for o in ET.fromstring(z.read(f)).iter(CORE + 'object'):
            me = o.find(CORE + 'mesh')
            if me is not None:
                V = np.array([[float(v.get(k)) for k in 'xyz'] for v in me.find(CORE + 'vertices')])
                T = np.array([[int(t.get(k)) for k in ('v1', 'v2', 'v3')] for t in me.find(CORE + 'triangles')])
                meshes[(key, o.get('id'))] = (V, T)
            cs = o.find(CORE + 'components')
            if cs is not None:
                comps[(key, o.get('id'))] = [((c.get(PROD + 'path') or key).lstrip('/'), c.get('objectid'), mat(c.get('transform'))) for c in cs]
    root = next(n for n in z.namelist() if n.lower().endswith('3dmodel.model') and n.count('/') == 1).lstrip('/')
    names = {}
    if 'Metadata/model_settings.config' in z.namelist():
        names = dict(re.findall(r'<object id="(\d+)">\s*<metadata key="name" value="([^"]*)"', z.read('Metadata/model_settings.config').decode('utf-8', 'replace')))
    out = {}
    for it in ET.fromstring(z.read(root)).iter(CORE + 'item'):
        oid = it.get('objectid'); parts = []; stack = [((root, oid), np.eye(4))]
        while stack:
            key, M = stack.pop()
            if key in comps:
                stack += [((p, c), M @ t) for p, c, t in comps[key]]
            elif key in meshes:
                V, T = meshes[key]
                parts.append((V @ M[:3, :3].T + M[:3, 3], T if np.linalg.det(M[:3, :3]) > 0 else T[:, ::-1]))
        nm = names.get(oid, 'object ' + oid); k = nm; i = 2
        while k in out: k = '%s #%d' % (nm, i); i += 1
        out[k] = parts
    return out


def load(fn):
    return load_3mf(fn) if fn.lower().endswith('.3mf') else load_stl(fn)


def build(parts):
    tot, bad = m3d.Manifold(), 0
    for V, T in parts:
        s = solid(V, T)
        if s is None: bad += 1
        else: tot = tot + s
    return tot, bad


def box(m):
    b = np.array(m.bounding_box()); return 'x %.1f..%.1f  y %.1f..%.1f  z %.1f..%.1f' % (b[0], b[3], b[1], b[4], b[2], b[5])


def main():
    try: sys.stdout.reconfigure(encoding='utf-8')
    except Exception: pass
    argv, files, move, zone = sys.argv[1:], [], None, None
    i = 0
    while i < len(argv):
        if argv[i] == '--move': move = [float(v) for v in argv[i + 1:i + 4]]; i += 4
        elif argv[i] == '--zone': zone = [float(v) for v in argv[i + 1:i + 7]]; i += 7
        elif argv[i].startswith('--'): i += 1
        else: files.append(argv[i]); i += 1
    if '--measure' in sys.argv:
        for fn in files:
            for nm, parts in load(fn).items():
                m, bad = build(parts); b = np.array(m.bounding_box()) if m.volume() > 0 else np.zeros(6)
                print('%s | %s: %d part(s), %.1f x %.1f x %.1f mm, %.0f mm3%s' % (fn.replace('\\', '/').split('/')[-1][:30], nm[:40], len(parts), b[3] - b[0], b[4] - b[1], b[5] - b[2], m.volume(),
                      '   <-- %d part(s) NOT a closed solid' % bad if bad else ''))
        return
    A, B = load(files[0]), load(files[1]); changed = 0
    if len(A) == 1 and len(B) == 1: B = {next(iter(A)): next(iter(B.values()))}
    for nm in A:
        if nm not in B: print('ONLY IN OLD : %s' % nm); changed += 1; continue
        a, ba = build(A[nm]); b, bb = build(B[nm])
        if ba or bb: print('CANNOT COMPARE: %s (%d old / %d new part(s) are not closed solids)' % (nm, ba, bb)); changed += 1; continue
        if move: a = a.translate(tuple(move))
        if zone:
            x0, x1, y0, y1, z0, z1 = zone
            zb = m3d.Manifold.cube((x1 - x0, y1 - y0, z1 - z0)).translate((x0, y0, z0)); a, b = a ^ zb, b ^ zb
            print('compared only inside the zone ' + box(zb))
        add, rem = b - a, a - b
        va, vr = add.volume(), rem.volume()
        if va < 0.05 and vr < 0.05:
            print('same        : %s (%.0f mm3)' % (nm[:50], a.volume())); continue
        changed += 1
        print('CHANGED     : %s   %.1f -> %.1f mm3' % (nm[:50], a.volume(), b.volume()))
        if va >= 0.05: print('     added   %8.2f mm3 in %s' % (va, box(add)))
        if zone and va >= 0.05:
            for pc in sorted([q for q in add.decompose() if q.volume() >= 0.5], key=lambda q: -q.volume())[:8]:
                print('        piece %8.2f mm3 in %s   <- new is solid where the old is open: can the mating part hit here?' % (pc.volume(), box(pc)))
        if vr >= 0.05: print('     removed %8.2f mm3 in %s' % (vr, box(rem)))
        if zone and vr >= 0.05:
            for pc in sorted([q for q in rem.decompose() if q.volume() >= 0.5], key=lambda q: -q.volume())[:8]:
                print('        piece %8.2f mm3 in %s   <- new is open where the old is solid: meant to cut here, or left over?' % (pc.volume(), box(pc)))
    for nm in B:
        if nm not in A: print('ONLY IN NEW : %s' % nm); changed += 1
    print('%d object(s) differ' % changed)


main()
