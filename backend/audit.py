from rig import *


def inspect_motion(rig, w, r, p, t, evs, failed=None, surface=None, bad_frames=None):
    from contact3d import FingerSurfaces
    surfaces=FingerSurfaces(rig)
    problems = []
    metrics = []
    lands = []
    s = rig.sign
    for start in range(0, len(t), 48):
        sl = slice(start,start+48)
        v,j = rig.skin(w[sl],r[sl]) if surface is None else (a[sl] for a in surface)
        overlaps=surfaces.find(v,r[sl,0],full=True)
        ids = rig.ids

        def flag(i, msg):
            if msg not in seen:
                problems.append((round(float(t[start + i]), 3), msg))
                seen.add(msg)

        mesh=ASSET[rig.h]
        if 'webTri' in mesh:
            tri=np.array(mesh['webTri']).reshape(-1,3)
            def area(verts):
                a,b,c=verts[:,tri].transpose(2,0,1,3)
                return norm(np.cross(b-a,c-a))[:,:,0]
            stretch=area(v)/np.maximum(area(rig.v[None]),1e-9)
        seen = set()
        window = [
            e
            for e in evs
            if e["b"] >= t[start] and e["a"] < t[min(start + 48, len(t) - 1)] + max(0.05, e.get("lead", 0.042))
        ]
        for i, u in enumerate(v):
            seen.clear()
            for k in np.flatnonzero(overlaps[i]):
                flag(i,surfaces.messages[k])
            if 'webTri' in mesh and (stretch[i].min()<.15 or stretch[i].max()>2.5):
                flag(i,"虎口局部拉伸或挤压")
            ti = t[start + i]
            aim = p[start + i]
            active = {int(pit): f for f, pit in enumerate(aim) if pit}
            depth = {}
            each = {}
            for e in window:
                if e["a"] - e.get("lead", 0.042) <= ti < e["b"]:
                    d = e["b"] - e["a"]
                    each[e["p"], e["f"]] = max(
                        0,
                        (6+e.get("travelMM",10))
                        * smooth(
                            (ti - e["a"] + e.get("lead", 0.042)) / e.get("lead", 0.042)
                        )
                        * smooth((e["b"] - ti) / min(0.05, d * 0.35))
                        - 6,
                    )
                    depth[e["p"]] = max(depth.get(e["p"], 0), each[e["p"], e["f"]])
            for pit, f in active.items():
                key = KEYS[pit - 21]
                a = u[ids == 3 + 4 * f]
                x, y, z = a[a[:, 1].argmin()]
                within = (
                    abs(x - key["x"]) <= key["w"] / 2
                    and -key["h"] <= z <= 0
                    and (not key["b"] or z <= -54.05)
                )
                err = abs(y - (12 if key["b"] else 0) + each.get((pit, f + 1), 0))
                if each.get((pit, f + 1), 0) > 1:
                    metrics.append((float(err), int(within)))
                    if failed is not None and (not within or err>1.3):
                        for e in window:
                            if e["p"]==pit and e["f"]==f+1 and e["a"]-1e-6<=ti<e["b"]+1e-6:
                                failed.add(e['eventId'])
                                if bad_frames is not None:bad_frames.add(start+i)
                    if not within:
                        flag(i, note_name(pit) + " 落点偏离")
                    if err > 1.3:
                        flag(i, note_name(pit) + " 键深偏差 > 1.3 mm")
                    if f == 0:
                        prox, dist = j[i, 3:5]
                        along = (
                            (np.array([x, y, z]) - prox)
                            @ unit(dist - prox)
                            / norm(dist - prox)[0]
                        )
                        elev = np.rad2deg(np.arcsin(-unit(dist - prox)[1]))
                        lands.append([float(along), float(elev)])
                        if along < 0.44 or elev > 65:
                            flag(i, "拇指触面需复核")
            near = u[(u[:, 1] < 11) & (u[:, 2] <= 0)]
            if near.size:
                x, y, z = near.T
                lo, hi = x.min() - 12, x.max() + 12
                for k in KEYS:
                    if k["x"] < lo or k["x"] > hi:
                        continue
                    dz = z <= (-54.05 if k["b"] else 0)
                    on = (abs(x - k["x"]) < k["w"] / 2 - 0.4) & dz
                    if (
                        on.any()
                        and (
                            y[on] < (12 if k["b"] else 0) - depth.get(k["p"], 0) - 1.3
                        ).any()
                    ):
                        flag(i, "键面相交 " + note_name(k["p"]))
            # distal joint and tip separation, not a complete mesh self-intersection test
            d = j[i, 1:].reshape(5, 4, 3)[:, 2:]
            if (
                np.linalg.norm(d[:, None, :, None] - d[None, :, None, :], axis=-1).min(
                    (2, 3)
                )
                + np.eye(5) * 99
            ).min() < 11:
                flag(i, "相邻手指过近")
    return problems, metrics, lands
