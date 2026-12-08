#!/usr/bin/env python3
"""Will a printed arm, pin, tab or snap hook carry its load?  Cantilever with the load at the tip. Standard library only.

  python beam_check.py --shape rect --b 6 --h 2.3 --length 28 --mass 150            (b = width, h = thickness in the load direction)
  python beam_check.py --shape round --d 4 --length 2.3 --force 3 --across-layers
  python beam_check.py --shape rect --b 5 --h 1.2 --length 10 --deflect 0.8          (snap hook: what does bending it 0.8 mm do?)

--mass grams (x 9.81) or --force newtons; --factor multiplies the load for knocks and handling (default 3)
--material PLA | PETG | ABS (typical filament values, not measured ones)
--across-layers  the bending pulls the printed layers apart (a peg standing up from the bed): strength x 0.5
--sustained      the load stays on for days: PLA creeps, keep stress under 25 % of its strength
Prints bending stress, shear stress, tip deflection and the margin. Exit code 1 if the margin is under 1."""
import sys, math
def a(n, d=None):
    return float(sys.argv[sys.argv.index(n) + 1]) if n in sys.argv else d
MAT = {'PLA': (3300.0, 50.0, 0.02), 'PETG': (2000.0, 45.0, 0.04), 'ABS': (2200.0, 38.0, 0.03)}     # E MPa, strength MPa, usable strain
m = sys.argv[sys.argv.index('--material') + 1].upper() if '--material' in sys.argv else 'PLA'
E, S, eps_ok = MAT[m]
shape = sys.argv[sys.argv.index('--shape') + 1]; L = a('--length')
if shape == 'round':
    d = a('--d'); I = math.pi * d ** 4 / 64; c = d / 2; A = math.pi * d * d / 4; ks = 4.0 / 3.0
else:
    b, h = a('--b'), a('--h'); I = b * h ** 3 / 12; c = h / 2; A = b * h; ks = 1.5
allow = S * (0.5 if '--across-layers' in sys.argv else 1.0) * (0.25 if '--sustained' in sys.argv else 1.0)
print('%s, E %.0f MPa, strength %.0f MPa -> allowed %.1f MPa%s%s' % (m, E, S, allow, ' (across layers)' if '--across-layers' in sys.argv else '', ' (sustained load)' if '--sustained' in sys.argv else ''))
if a('--deflect') is not None:
    y = a('--deflect'); F = 3 * E * I * y / L ** 3; strain = 3 * c * y / L ** 2
    print('bending the tip %.2f mm needs %.2f N and strains the root %.2f %% (usable for %s: about %.0f %%)' % (y, F, 100 * strain, m, 100 * eps_ok))
    ok = strain <= eps_ok
    print('VERDICT: %s' % ('ok on paper' if ok else 'FAIL - it will crack or stay bent: make it longer or thinner'))
    sys.exit(0 if ok else 1)
k = a('--factor', 3.0)
F = (a('--force') if a('--force') is not None else a('--mass') * 9.81 / 1000.0) * k
sig = F * L * c / I; tau = ks * F / A; y = F * L ** 3 / (3 * E * I)
print('load %.2f N (factor %.1f included) at %.1f mm: bending %.1f MPa, shear %.1f MPa, tip moves %.3f mm' % (F, k, L, sig, tau, y))
margin = allow / max(sig, 2 * tau, 1e-9)
print('margin %.1f%s' % (margin, '' if L / (2 * c) > 3 else '   (short and stubby: real failure is at the root corner, add a fillet)'))
print('VERDICT: %s' % ('ok on paper' if margin >= 1 else 'FAIL - thicken in the load direction (stiffness goes with thickness cubed), shorten, or turn the print so layers run along the part'))
sys.exit(0 if margin >= 1 else 1)
