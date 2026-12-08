#!/usr/bin/env python3
"""Put the user's own Bambu Studio print profile into a 3mf, so the file slices the way the user prints. Standard library only.

  python apply_profile.py in.3mf out.3mf [--layer 0.2 | 0.16 | 0.12] [--name "<preset name>"] [--threshold 30] [--list]

--layer picks the user's support profile for that layer height (0.2 -> "서포트 설정", 0.16 -> "서포트 설정 0.16",
0.12 -> "서포트 설정 0.12"); --name picks any other user preset. The preset is read LIVE from Bambu Studio's settings folder
(the user edits it there), and from the copy in ../profiles only if that folder is missing. Its parent system presets are
merged underneath, then everything is written over the process settings in the 3mf's project settings.
--threshold is the user's overhang rule (support below this angle from horizontal, default 30). It overrides the preset's own
value and the script says so when they differ. Use --threshold preset to keep the preset's value.
Prints every setting that changed. Afterwards slice and run check_gcode.py: a setting written into the file is not yet a
setting the slicer used."""
import sys, os, json, zipfile, glob
BY_LAYER = {'0.2': '서포트 설정', '0.20': '서포트 설정', '0.16': '서포트 설정 0.16', '0.12': '서포트 설정 0.12'}
META = {'from', 'inherits', 'name', 'version', 'print_settings_id', 'setting_id', 'type', 'instantiation', 'description', 'base_id', 'user_id'}
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(os.environ.get('APPDATA', ''), 'BambuStudio')


def find(name):
    for pat in (os.path.join(ROOT, 'user', '*', 'process', name + '.json'), os.path.join(ROOT, 'system', '*', 'process', name + '.json'),
                os.path.join(HERE, '..', 'profiles', 'process', name + '.json')):
        hit = sorted(glob.glob(pat))
        if hit: return hit[0]
    return None


def resolve(name):
    chain, cur = [], name
    while cur:
        fn = find(cur)
        if not fn: print('  (parent preset "%s" not found: only the settings above it are applied)' % cur); break
        d = json.load(open(fn, encoding='utf-8')); chain.append((cur, fn, d)); cur = d.get('inherits')
    merged = {}
    for nm, fn, d in reversed(chain): merged.update({k: v for k, v in d.items() if k not in META})
    return merged, chain


def main():
    try: sys.stdout.reconfigure(encoding='utf-8')
    except Exception: pass
    a = sys.argv[1:]
    def opt(n, d=None): return a[a.index(n) + 1] if n in a else d
    if '--list' in a:
        for fn in sorted(glob.glob(os.path.join(ROOT, 'user', '*', 'process', '*.json'))) or sorted(glob.glob(os.path.join(HERE, '..', 'profiles', 'process', '*.json'))):
            d = json.load(open(fn, encoding='utf-8')); print('%-40s inherits %-34s threshold %s' % (d.get('name'), d.get('inherits'), d.get('support_threshold_angle', '(parent)')))
        return
    src, dst = a[0], a[1]
    name = opt('--name') or BY_LAYER[opt('--layer', '0.2')]
    merged, chain = resolve(name)
    if not chain: sys.exit('preset "%s" not found' % name)
    print('profile: ' + '  <-  '.join('%s%s' % (nm, '' if ROOT and fn.startswith(ROOT) else ' (saved copy)') for nm, fn, d in chain))
    th = opt('--threshold', '30')
    if th != 'preset':
        if str(merged.get('support_threshold_angle')) != th:
            print('NOTE: the preset says support threshold %s, the user\'s rule is %s -> %s is written' % (merged.get('support_threshold_angle'), th, th))
        merged['support_threshold_angle'] = th
    zi = zipfile.ZipFile(src); zo = zipfile.ZipFile(dst, 'w', zipfile.ZIP_DEFLATED); n = 0
    for it in zi.infolist():
        data = zi.read(it.filename)
        if it.filename == 'Metadata/project_settings.config':
            d = json.loads(data)
            for k, v in sorted(merged.items()):
                old = d.get(k)
                if isinstance(old, list) and not isinstance(v, list): v = [v] * len(old)
                elif isinstance(old, list) and isinstance(v, list) and len(v) == 1 and len(old) > 1: v = v * len(old)
                elif isinstance(old, str) and isinstance(v, list) and len(v) == 1: v = v[0]
                if old != v:
                    d[k] = v; n += 1
                    if k in chain[0][2] or k == 'support_threshold_angle' or k == 'layer_height': print('  %s: %s -> %s' % (k, old, v))
            d['print_settings_id'] = name
            data = json.dumps(d, indent=4, ensure_ascii=False).encode('utf-8')
        zo.writestr(it, data)
    zo.close(); print('%d setting(s) changed (the ones the user set, the threshold and the layer height are listed above); wrote %s' % (n, dst))


main()
