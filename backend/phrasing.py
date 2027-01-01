"""Whole-hand release and preparation in score time, before the GNM fit.

A plan row is [dx, lift, dz] in mm, pitch, roll in radians, relaxation
weight and forearm slope. The latter four channels describe relative motion.
Distances scale with key width and the hand's own knuckle span. Timing and
amplitudes are animation priors, not measurements of human limits.
"""
import numpy as np
from rig import P
from fingering import travel_time


def ease(x):
    x = np.clip(x, 0., 1.)
    return x*x*x*(10.+x*(-15.+6.*x))


def support(notes):
    """Union all *physical* contacts of this hand, keeping both boundary
    groups. The note ends here are releases, not nominal score durations.
    Include downstrokes and glissando turns before ordering the intervals.
    """
    spans = []
    for e in notes:
        a, b = e['a']-e['lead'], e['b']
        if e.get('glide'):
            a -= e.get('turnIn', 0.)
            b += e.get('turnOut', 0.)
        spans.append((a, b, e))
    blocks = []
    for a, b, e in sorted(spans, key=lambda x: x[0]):
        if not blocks or a > blocks[-1][1]+1.e-6:
            blocks.append([a, b, [e], [e]])
            continue
        last = blocks[-1]
        if a <= last[0]+1.e-6:
            last[2].append(e)
        if b > last[1]+1.e-6:
            last[3] = [e]
        elif b >= last[1]-1.e-6:
            last[3].append(e)
        last[1] = max(last[1], b)
    return blocks


def build(m, t, blocks, breadth):
    """Retime the unloaded reach before testing the swept paths. Preserve
    every source pose on the support intervals, including overlapping voices.
    A long silence has an initial release, quiet recovery and a preparation,
    with no dependency on missing samples in adjacent rendering tiles.
    """
    out = np.zeros((len(t), 7))
    if not blocks or len(t) < 2:
        return out
    wrist = m[:, 24:26].mean(1)
    unit = max(.045, travel_time((breadth+P)/P))
    for i, (_, start, _, leaving) in enumerate(blocks):
        if start >= t[-1]:
            break
        stop, _, arriving, _ = (blocks[i+1] if i+1 < len(blocks)
                                else (np.inf, np.inf, [], []))
        if stop <= t[0]:
            continue
        gap = stop-start
        if gap <= .5*unit:
            continue
        sl = slice(np.searchsorted(t, start, side='right'), np.searchsorted(t, stop))
        u = t[sl]-start
        if not u.size:
            continue
        v = stop-t[sl]
        released = any('artEnd' in e for e in leaving)
        linked = any('legato' in e.get('art', ()) for e in leaving+arriving)
        accent = max((e.get('accent', 0)*e['v']/127 for e in arriving), default=0.)
        # Use the raw, finger-aware palm positions at both boundaries, not
        # the distance from the lowest previous key to the next note.
        # Bound the reach horizon strictly inside the solver's tile overlap.
        horizon = min(gap, 1.25)
        end = start+horizon
        travel = 0.
        direction = 0.
        if t[0] <= start and end <= t[-1]+1.e-7:
            ends = np.array([np.interp([start, end], t, wrist[:,j]) for j in (0,2)])
            delta = ends[:,1]-ends[:,0]
            travel = np.linalg.norm(delta)
            direction = np.tanh(delta[0]/breadth)
            # The source often arrives very early, sliding level along the
            # keybed. Accelerate after release, brake before the downstroke.
            duration = min(horizon, 5*unit+1.3*travel_time(travel/P))
            if duration > 0:
                phase = ease(u/duration)
                weight = ease(u/unit)*ease((horizon-u)/unit)
                weight *= ease((horizon-unit)/(2*unit))
                for j, col in enumerate((0,2)):
                    wanted = ends[j,0]+delta[j]*phase
                    m[sl,:,col] += (weight*(wanted-wrist[sl,col]))[:,None]
        extent = np.tanh(travel/(2*breadth))
        room = ease((gap-.5*unit)/((2.5 if released else 4.0)*unit))
        length = 1.-np.exp(-gap/(5*unit))
        peak = P*(.24+.8*length+1.12*extent)
        if linked and not released:
            peak *= .62+.38*extent
        # One envelope for articulation and distance. A detached attack
        # releases more promptly but does not add a second wrist bounce.
        rise = min(gap*(.34 if released else .43), unit*(1.3 if released else 2.5)+.11*extent)
        # By the end of a long rest there is no memory of the preceding
        # reach. An arbitrary seek into that rest must give the same pose.
        recent = 1.-ease((gap-.8)/.45)
        fall = min(gap-rise, unit*3.35+.10*extent*recent)
        if released:
            peak = max(peak, .65*P)
        opened = ease(u/rise)
        landing = ease(v/fall)
        crest = opened*landing
        # Relax towards a low rest after the reach. On extended rests the
        # wrist moves once, settles, then approaches from a small hover.
        recover = ease((u-rise)/(.35+.2*extent))*ease((gap-.45)/.55)
        height = peak+(P*.34-peak)*recover
        prep = ease((fall+2.2*unit-v)/(2.2*unit))
        height += prep*(recover*.22*P+min(1.,accent)*P*.17)
        y = crest*room*height
        out[sl,1] = y
        # Lag of the knuckles behind the wrist changes sign on approach.
        # The arm and hand have different phase and different travel.
        swing = np.tanh(y/(1.2*P))
        moving = 1.-ease((u-.6)/.6)
        # Return only slightly towards the key lip. A long lateral reach
        # needs *less* retreat; keep a direct path over the destination.
        out[sl,2] = swing*(.44-.18*extent*moving)*P
        out[sl,3] = swing*(-.15-.075*(1.-opened)+.12*(1.-landing))
        out[sl,4] = direction*swing*moving*(.09-.17*ease(u/horizon))
        out[sl,5] = ease(y/(1.4*P))*(.55+.45*opened)
        out[sl,6] = swing*(.085-.06*landing+.03*(1.-opened))
    return out


def clearance(plan, dy):
    """Blend the crossing envelope into the same reach. Do not add two
    vertical displacements or re-lift a hand after the contact solve."""
    extra = np.maximum(0.,dy-plan[:,1])
    weight = np.tanh(extra/(2*P))
    plan[:,1] += extra
    plan[:,3] -= .065*weight
    plan[:,5] += (1.-plan[:,5])*.86*weight
    plan[:,6] += .045*weight

