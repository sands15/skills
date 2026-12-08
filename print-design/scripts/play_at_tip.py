#!/usr/bin/env python3
"""How far can the free end of a pivoting part wander sideways, and does its catch still hold?  Standard library only.

  python play_at_tip.py --hole 2.2 --pin 2.0 --bearing 1.3 --arm 28 --engagement 1.8
                        [--side-play 0.5] [--axial-slack 0.6 --backing 7] [--print-error 0.15]

--hole / --pin   diameters of the pivot (use what the printer really makes; --print-error is added to the clearance)
--bearing        length over which the hole really touches the pin (subtract counterbores and chamfers)
--arm            distance from the pivot to the feature that must stay engaged (a stub in a slot, a hook, a magnet)
--engagement     how deep that feature sits in its mate, measured along the pivot axis
--side-play      how far the mating part itself can shift along that axis
--axial-slack    free distance the part can slide along the pin; --backing = distance from the pivot to the edge of
                 whatever backs the part up sideways (a wall, a washer). Leave both out if a wall backs the whole part.
Prints the tilt each cause allows and the sideways travel at the tip. Exit code 1 if the worst case can leave the mate."""
import sys, math
def a(n, d=None):
    return float(sys.argv[sys.argv.index(n) + 1]) if n in sys.argv else d
hole, pin, bearing, arm, eng = a('--hole'), a('--pin'), a('--bearing'), a('--arm'), a('--engagement')
side, slack, back, err = a('--side-play', 0.0), a('--axial-slack'), a('--backing'), a('--print-error', 0.15)
clr = hole - pin + err
t1 = math.atan2(clr, bearing); p1 = arm * math.tan(t1)
print('pivot clearance %.2f mm (incl. %.2f print error) over %.2f mm of bearing: tilt %.1f deg -> %.2f mm at the tip' % (clr, err, bearing, math.degrees(t1), p1))
p2 = 0.0
if slack is not None:
    if back:
        t2 = math.atan2(slack, back); p2 = arm * math.tan(t2)
        print('axial slack %.2f mm against a backing edge %.1f mm from the pivot: tilt %.1f deg -> %.2f mm at the tip' % (slack, back, math.degrees(t2), p2))
    else:
        p2 = slack; print('axial slack %.2f mm, part backed over its whole length: %.2f mm at the tip' % (slack, p2))
if slack is not None and back:
    worst = min(p1, p2)
    print('whichever stops the tilt first counts: %.2f mm (this assumes something holds the part on the pin, e.g. a retainer or a pin head;' % worst)
    print('   without that the part just slides off the backing and the larger figure, %.2f mm, applies)' % max(p1, p2))
else:
    worst = p1 + p2
left = eng - side - worst
print('engagement %.2f - mate side play %.2f - tip travel %.2f = %.2f mm left' % (eng, side, worst, left))
if left < 0.5:
    print('VERDICT: FAIL - the catch can come out (under 0.5 mm left). Options: longer bearing (a boss), a wall or washer that backs the part up to the tip,')
    print('         a deeper catch, a magnet that pulls the tip towards its mate, or a second pivot point.')
    sys.exit(1)
print('VERDICT: ok on paper - still confirm with the real part')
