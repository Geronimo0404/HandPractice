"""Hand-thesia 27-point pose -> fixed-length GNM chains. All distances in mm.
Analytic Jacobian + compliance solve for 15 simultaneous contact coordinates.
Per-finger flexion coordinates are relative; thumb has independent opposition.
"""

from planner import *
from webskin import WebPatch

ASSET = json.loads((Path(__file__).resolve().parents[1] / "shared" / "rig.json").read_text())


def norm(x):
    return np.linalg.norm(x, axis=-1, keepdims=True)


def unit(x):
    return x / np.maximum(1e-10, norm(x))


def tr(x):
    return x.swapaxes(-1, -2)


def rotate(r, v):
    return (r @ v[..., None])[..., 0]


def skew(v):
    x, y, z = np.moveaxis(v, -1, 0)
    o = x * 0
    return np.stack([o, -z, y, z, o, -x, -y, x, o], -1).reshape(v.shape[:-1] + (3, 3))


def align(a, b):
    k = skew(np.cross(a, b))
    return (
        np.eye(3) + k + k @ k / np.maximum(1e-6, 1 + (a * b).sum(-1))[..., None, None]
    )


def axisrot(v, t):
    k = skew(v)
    return (
        np.eye(3)
        + k * np.sin(t)[..., None, None]
        + k @ k * (1 - np.cos(t))[..., None, None]
    )


def smooth(v):
    s = np.clip(v, 0, 1)
    return s * s * (3 - 2 * s)


def blur(x):
    y = x.copy()
    y[1:-1] = (x[:-2] + 2 * x[1:-1] + x[2:]) * 0.25
    return y


class Rig:
    def __init__(self, h):
        d = ASSET[h]
        self.h = h
        self.sign = 1 if h == "R" else -1
        self.v = np.array(d["v"]).reshape(-1, 3)
        self.thumb_patch = np.asarray(d.get("thumbPatch",[]))
        self.web = WebPatch(d,self.v)
        self.j = np.array(d["j"])
        self.parents = d["parent"]
        self.w = np.zeros((len(self.v), 21))
        for i, b, w in d["w"]:
            self.w[i, b] = w
        # Stable ties follow asset order, as in Three.js. The exported asset
        # is already sparse, but also accept the old five-weight template.
        rows = np.where((self.w > 0).sum(1) > 4)[0]
        for i in rows:
            ranked = sorted(((k, a) for j,k,a in d["w"] if i == j), key=lambda p:-p[1])
            for k,_ in ranked[4:]:
                self.w[i,k] = 0
        self.w /= self.w.sum(1)[:, None]
        self.b = self.j[1:].reshape(5, 4, 3)
        self.rel = np.diff(self.b, axis=1)
        self.length = norm(self.rel)
        self.ids = np.argmax(self.w, axis=1)
        # Hinge-only volume recovery. On a two-bone blend rotate the
        # radius about the common joint without scaling the finger.
        self.hinges=[]
        for b in range(1,21):
            if b%4==0:continue
            a=self.parents[b]
            if a==0 and b==1:continue
            ids=np.flatnonzero((self.w[:,a]+self.w[:,b]>.999999)&
                               (self.w[:,a]>.005)&(self.w[:,b]>.005))
            radius=norm(self.v[ids]-self.j[b])[:,0]
            self.hinges.append((b,ids,radius))
        self.pads = []
        for f in range(5):
            ids = np.where(self.ids == 3 + 4 * f)[0]
            pts = self.v[ids] - self.b[f, 3]
            # Surface support, excluding the proximal part of the thumb's distal phalanx.
            keep = (pts @ unit(self.rel[f, 2])) > (-16 if f == 0 else -13)
            self.pads.append(pts[keep])


    def solve(self,raw,notes,times,steer=None,space=None,flight=None):
        """Retain the baseline grip unless the surface fails under load.
        Only retry a stressed reach. Test the new solution on the same
        contacts before accepting it, never silently drop a finger."""
        args=raw,notes,times,steer,space,flight
        first=self._fit(*args)
        p=first[3]
        rows=np.flatnonzero((p[:,0]!=0)&(p[:,4]!=0))
        if not len(rows):return first
        breadth=np.array([k["x"] for k in KEYS])
        dx=self.sign*(breadth[p[rows,4]-21]-breadth[p[rows,0]-21])
        rows=rows[dx>self.length[[0,4],:,0].sum()-P]
        if not len(rows):return first
        from posture import load_errors
        errors=load_errors(self,first,rows,notes,times)
        if not errors.any():return first
        # Extend a correction across the physical hold. Keep onset/release
        # smooth even if the instantaneous lowest mesh vertex changes.
        gain=np.zeros(len(times))
        for group in np.split(rows,np.flatnonzero((np.diff(rows)>1)|
                     np.any(np.diff(p[rows],axis=0)!=0,axis=1))+1):
            if not errors[group].any():continue
            edge=smooth((times-times[group[0]]+.105)/.073)
            tail=smooth((times[group[-1]]+.052-times)/.052)
            gain=np.maximum(gain,edge*tail)
        alt=self._fit(*args,retry=gain)
        region=np.flatnonzero((gain>0)&p.any(1))
        extra=np.setdiff1d(region,rows)
        if len(extra):errors+=load_errors(self,first,extra,notes,times)
        check=load_errors(self,alt,region,notes,times)
        # Reject trading a miss for a different failed note.
        if check.sum()>=errors.sum() or np.any((check>0)&(errors==0)):return first
        return alt


    def _fit(self, raw, notes, times, steer=None,space=None,flight=None,retry=None):
        import transitions
        s = self.sign
        n = len(times)
        o = np.zeros(n)
        I = np.eye(3)
        if space is None:space=np.ones(n)
        wrist = raw[:, 24:26].mean(1)
        arm = raw[:, 26] - wrist
        across = unit((raw[:, 25] - raw[:, 24]) * s)
        yaw = np.clip(
            0.65 * np.arctan2(-across[:, 2], across[:, 0])
            + 0.14 * np.arctan2(arm[:, 0], arm[:, 2]),
            -0.31,
            0.31,
        )
        tilt = np.clip(0.045 + (raw[:, 10, 1] - wrist[:, 1]) * 0.006, -0.05, 0.16)
        roll = np.clip(across[:, 1] * 0.45, -0.15, 0.15)
        root = (
            axisrot(I[1], blur(yaw))
            @ axisrot(I[2], blur(roll))
            @ axisrot(I[0], blur(tilt))
        )
        # Align the measured metacarpal arch with the GNM wrist and knuckle offsets.
        wp = blur(wrist.copy())
        wp[:, 1] = np.clip(wp[:, 1] + 17, 32, 76)
        wp[:, 2] += 18
        wp[:, 0] -= s * 5
        target = raw[:, [3, 8, 13, 18, 23]].copy()
        target[:, :, 1] = np.clip(target[:, :, 1] * 0.62 + 2, 4, 23)
        target[:, :, 2] = np.clip(target[:, :, 2], -93, -8)
        # Track preparation and release on black keys separately from target depth.
        black_outer = np.zeros((n, 2))
        active = np.zeros((n, 5))
        pitches = np.zeros((n, 5), int)
        repeating = set()
        for a, b in zip(notes, notes[1:]):
            if a["p"] == b["p"] and b["a"] - a["a"] < 0.24 and a["f"] != b["f"]:
                repeating.update([id(a), id(b)])
        pressed = np.zeros((n, 5))
        height = np.zeros_like(pressed)
        xfix = pressed.copy()
        zfix = pressed.copy()
        wide_release=np.zeros_like(active)
        strike={round(e["a"],4) for e in notes if not e.get("rolled")}
        # A simultaneous replacement chord also needs room to land.
        # Retain the preparation of every incoming digit and let only
        # *outgoing* digits yield once their keys have returned.
        incoming={}
        for e in notes:
            if not (e.get('rolled') or e.get('glide') or e.get('transfer')):
                incoming.setdefault(round(e['a'],6),set()).add(e['f'])

        fans={}
        for e in notes:
            fans.setdefault(round(e["b"],4),[]).append(KEYS[e["p"]-21]["x"])
        strike={k for k in strike if k in fans and max(fans[k])-min(fans[k])>95}
        # Ease the trailing fingers off a released chord as soon as the
        # key has returned, even while a different finger is already down.
        gesture=np.zeros_like(active)
        for note in notes:
            if note.get("glide"):continue
            i = note["f"] - 1
            k = KEYS[note["p"] - 21]
            start = note["a"]
            end = note["b"]
            d = end - start
            rapid = id(note) in repeating
            lead = .018 if rapid or note.get('transfer') else .042
            note["lead"] = lead
            # Approach with the striking finger. An accent adds a small
            # stroke, never a second attack or a full-hand lift.
            if note.get('accent'):
                u=(times-start+lead)
                lift=note['accent']*P*.13
                gesture[:,i]=np.maximum(gesture[:,i],lift*smooth((u+.112)/.085)*smooth(-u/.035))
            if 'artEnd' in note:
                # Follow key return even if another voice holds the wrist.
                u=times-end
                bounce=min(P*.50,P*d/.22)
                gesture[:,i]=np.maximum(gesture[:,i],bounce*smooth((u+.012)/.055)*smooth((.16-u)/.11))
            if end + 0.12 < times[0] or start - 0.12 > times[-1]:
                continue
            env = smooth((times - start + lead) / lead) * smooth(
                (end - times) / min(0.05, d * 0.35)
            )
            down = (times >= start - 1e-7) & (times < end - 1e-7)
            # Give a long finger time to approach over a sustained bass.
            # No change to attack time, key travel or the preceding release.
            advance = .014 if i==2 and any(
                e["f"]==5 and e["a"] < start-.10 and e["b"] > start
                and not e.get("glide") for e in notes) else 0.
            pre = (
                smooth((times - start + 0.065) / 0.048)
                * smooth((end + 0.036 - times) / 0.036)
                if rapid
                else smooth((times - start + 0.105 + advance) / (0.073 + advance))
                * smooth((end + 0.052 - times) / 0.056)
            )
            if note.get('transfer'):
                pre=smooth((times-start+.044)/.035)*smooth((end+.052-times)/.056)
            if k["b"] and i in (0,4):
                col = i//4
                black_outer[:,col] = np.maximum(black_outer[:,col],pre)
            if round(end,4) in strike and not rapid:
                recoil=smooth((times-end+min(.025,d*.17))/.048)*space
                wide_release[:,i]=np.maximum(wide_release[:,i],recoil*smooth((end+.155-times)/.10))
                pre*=1-recoil*(1-smooth(env/.34))

            arrival=incoming.get(round(end,6),())
            if len(arrival)>1 and i+1 not in arrival and not rapid:
                return_time=min(.05,d*.35)
                free=smooth((times-end+return_time)/max(return_time,.001))
                pre*=1.-free*(1.-smooth(env/.34))
            use = pre > 0
            tip = target[use, i]
            x = k["x"]
            black = k["b"]
            # Thumb contacts on its radial edge; keep other fingers near the front lip of black keys.
            z = np.clip(tip[:, 2], -86, -67) if black else np.clip(tip[:, 2], -39, -12)
            if black and i == 0:
                # Aim the radial pad 9.45 mm inside the front edge. Let the
                # longer fingers move deeper on widely spaced black chords.
                z = np.maximum(z, -63.5)
            if not black and rapid:
                z = np.full_like(z, [-8, -24, -44, -35, -19][i])
            if not black and not i:
                out = s * (wp[use, 0] - x)
                x = x - s * 3.5 * smooth((out - 61) / 14)
                z = np.maximum(z, -39 + 32 * smooth((out - 61) / 14))
            if note.get('passIn') or note.get('passOut'):
                # Short fingers use the lip, long fingers the interior.
                # On a repeated key the arriving digit can take the deeper
                # lane without passing through the old distal pad.
                if note.get('passIn') and i not in (0,4):
                    z=np.full_like(z,-82. if black else -38.)
                if note.get('passOut'):
                    z=np.full_like(z,-63.5 if black else -15.)
                x=x+s*k["w"]*.12
            x,z=transitions.pad(note,s,x,z,env[use],times[use])
            tip[:, 0] += (x - tip[:, 0]) * pre[use]
            tip[:, 2] += (z - tip[:, 2]) * pre[use]
            tip[:, 1] = tip[:, 1] * (1 - pre[use]) + pre[use] * (
                (12 if black else 0) + 6 - 16 * env[use]
            )
            dominate = (env > pressed[:, i]) & (env > 0)
            height[dominate, i] = (12 if black else 0) + 6 - 16 * env[dominate]
            xfix[dominate, i] = np.broadcast_to(x, (use.sum(),))[dominate[use]]
            zfix[dominate, i] = z[dominate[use]]
            pressed[:, i] = np.maximum(pressed[:, i], env)
            target[use, i] = tip
            active[:, i] = np.maximum(active[:, i], pre)
            pitches[down, i] = note["p"]
        # Resolve overlapping preparation windows by activation, not list order.
        gain = smooth(pressed / 0.32)
        for dim, field in enumerate([xfix, height, zfix]):
            target[:, :, dim] += gain * (field - target[:, :, dim])
        target[:,:,1]+=gesture*(1-gain)
        active = np.maximum(active, gain)
        # Anticipate the next key with the wrist after an outside finger
        # releases. Translation is a prior, so loaded pads retain priority.
        solitary=1-smooth((pressed.sum(1)-pressed.max(1))/.5)
        position=target[:,:,0]-s*np.array([-51.,-23.,2.,26.,50.])
        pull=np.clip(position-wp[:,0,None],-50,50)*pressed**2
        wp[:,0]+=.56*space*solitary*pull.sum(1)*wide_release.max(1)
        # Leave clearance at the white-key apron when an octave collapses.
        white=((target[:,:,2]>-54)*pressed).max(1)
        wp[:,2]+=13*space*solitary*white*wide_release.max(1)
        # A forecast wrist may be on its way to the next register while
        # one pad is still anchored. Charge the excess reach to the palm
        # before solving the joints. The other voices' approach envelopes
        # reserve their own support; never steer through the opposing hand.
        from posture import support_thumb
        support_thumb(self,wp,target,active,space)
        # Allow the palm to travel into the black keys on wide black-key
        # chords. The inner white keys can use their narrow rear surfaces.
        black_thumb = smooth((-target[:, 0, 2] - 51) / 12) * active[:, 0]
        wide = (
            smooth((abs(target[:, 4, 0] - target[:, 0, 0]) - 119) / 34)
            * active[:, 4]
            * black_thumb
        )
        # During a free flight, bring the wrist along with the thumb.
        # A sustained neighbour or a genuine underpass keeps its anchor.
        # The destination is expressed in wrist space, mirrored for L/R.
        radial_offset=abs(self.b[1,0,0])
        alone=1-active[:,1:].max(1)
        need=np.clip(s*(target[:,0,0]-wp[:,0])+2*radial_offset,0,2*radial_offset)
        shift=blur(blur(blur(active[:,0]*alone*need)))
        wp[:,0]+=s*shift
        target[:,1:,0]+=s*shift[:,None]*(1-active[:,1:])
        # A black-key thumb opposite a loaded longer finger needs the
        # whole hand farther in. Keep white notes on their rear surface.
        support = black_thumb*active[:,1:].max(1)
        wp[:,2] -= 14*support
        for finger in range(1, 4):
            reach = np.maximum(wide,.76*support) * active[:, finger]
            target[:, finger, 2] += reach * np.minimum(0, -77 - target[:, finger, 2])
        # Let a wide chord open from the entire palm. Inner digits may
        # contact farther along the keys, and unplayed fingers relax.
        span = np.zeros(n)
        for i in range(4):
            for j in range(i+1,5):
                span=np.maximum(span,active[:,i]*active[:,j]*
                                smooth((abs(target[:,j,0]-target[:,i,0])-96)/58))
        spread = span * smooth((active.sum(1)-2.))
        spread *= (1-.63*black_thumb) * (.50+.50*smooth((s*(target[:,2,0]-target[:,0,0])-50)/27))
        # Short pinky on a black key opposite a white thumb needs depth.
        spread *= 1.-(1-black_thumb)*active[:,4]*smooth((-target[:,4,2]-51)/12)
        # The thumb uses a continuous surface, not a fixed point at the lip.
        # A diagonal reach (outer knuckles deep, thumb at the front) can
        # open from the wrist before we spend the last CMC rotation.
        width=s*(wp[:,0]-target[:,0,0])
        depth=((-target[:,1:,2]+target[:,0,None,2])*active[:,1:]).max(1)
        # The standard white-key depth band is -39..-7 mm (above).
        # Only the extra reach beyond that band needs a second wrist prior.
        front_band=39.-7.
        diagonal=(span*active[:,0]*(1-black_thumb)*smooth((width-2.5*P)/P)
                  *smooth((depth-front_band)/P))
        wp[:,0]-=s*(P*.55)*diagonal
        wp[:,2]+=P*.24*diagonal
        root=axisrot(I[1],s*diagonal*P/self.length[2,:,0].sum()*.6)@root
        target[:,0,0]+=s*diagonal*P*.13
        target[:,0,2]+=diagonal*np.minimum(0.,-1.44*P-target[:,0,2])
        # Orient the knuckle line toward the chord centre of pressure.
        inward = smooth((85-s*(target[:,2,0]-target[:,0,0]))/45)*active[:,2]*active[:,0]
        root=axisrot(I[1],-s*spread*(.048+.11*inward))@root
        # Roll toward the little finger when a white-key outer span
        # leaves little room between the thumb and third finger. Rotate
        # before FK, then refit the pads within their own key surfaces.
        radial = s*(target[:,2,0]-target[:,0,0])
        white3 = 1-smooth((-target[:,[0,2,4],2].min(1)-51.)/10.)
        load = span*active[:,0]*active[:,2]*active[:,4]*white3*(1-active[:,1])
        # Do not roll the wrist for a fleeting overlap during a handoff.
        # Both preparation and release use the same sustained contact group.
        sustain=np.zeros(n)
        held=np.flatnonzero((pressed[:,[0,2,4]]>.42).all(1))
        if len(held):
            for group in np.split(held,np.flatnonzero(np.diff(held)>1)+1):
                a,b=times[group[0]],times[group[-1]]
                if b-a<.10:continue
                move=smooth((b-a-.10)/.10)*smooth((times-a+.17)/.14)*smooth((b+.17-times)/.14)
                sustain=np.maximum(sustain,move)
        lean = load*smooth((102.-radial)/32.)*sustain
        target[:,0,0] -= 1.1*s*load*sustain*smooth((radial-84.)/12.)*(1-smooth((radial-105.)/10.))
        close = smooth((74.-radial)/19.)
        root = axisrot(I[1],-s*.06*lean) @ root @ axisrot(I[0],-.1*lean)
        root = root @ axisrot(I[2],-s*(.33+.10*close)*lean)
        target[:,0,0] += s*(.9+1.8*close)*lean
        target[:,4,0] += s*(4.3+.35*close)*lean
        target[:,2,0] += s*(1.75-.35*close)*lean
        target[:,0,2] += (.6+.65*close)*lean
        target[:,4,2] += (-8.+12*close)*lean
        target[:,2,2] += (2.-7*close)*lean
        import synergy
        gains=synergy.groups(notes,times,s)
        root=synergy.orient(wp,root,target,active,s,gains)
        root=synergy.exchange(wp,root,target,active,s,notes,times)
        transitions.landing(notes,times,s,target,active)
        root,rapid_gain=transitions.balance(wp,root,notes,times,s)
        from flow import grip
        root,support_grip=grip(notes,times,s,wp,root,target,active)
        # Use the playing area of the key when the anchors approach
        # the hand's natural open reach. Respect the previous grip if it
        # uses an explicitly planned centre of pressure.
        from posture import reach_surface
        open_hand=np.zeros(n)
        if retry is not None:
            root,open_hand=reach_surface(self,wp,root,target,active,retry)
        from posture import seat_thumb
        root,seat=seat_thumb(self,wp,root,target,active,space)
        # Two virtual metacarpals pivot at the wrist. Keep their original
        # lengths. Unfold the ulnar arch on reaches and loaded outer keys.
        curl = .091*(1-.94*span)*(1-.88*np.maximum(active[:,3],active[:,4]))
        # A wide black-key 1-5 grip needs room beneath the inner knuckles.
        # Fade this prior out as any inner digit prepares for contact.
        bridge = (black_outer.prod(1) * span * (1-active[:,1:4].max(1))**2)
        bridge = np.minimum(bridge,blur(bridge))
        root = axisrot(I[1],s*.06*bridge) @ root @ axisrot(I[0], .08*bridge)
        wp[:,1] += 17*bridge
        wp[:,2] += 9*bridge
        curl += .048*bridge
        cup=axisrot(I[2],-s*blur(curl)[:,None]*np.array([.56,1]))
        palm=np.broadcast_to(self.b[:,0],(n,5,3)).copy()
        palm[:,3:]=rotate(cup,palm[:,3:])
        base=rotate(root[:,None],palm)
        target[:,4,0] += .7*s*spread*active[:,4]
        target[:,0,0] -= 2.0*s*spread*active[:,0]
        # Allow room for the thumb flank next to a white octave.
        octave = span*active[:,0]*active[:,4]*(1-black_thumb)*smooth(3-active.sum(1))
        target[:,0,2] += 3.5*octave
        target[:,0,0] += 1.05*s*octave
        wp[:,1] += spread*np.maximum(0.,58.-wp[:,1])
        wp[:,2] += spread*16.
        for f in range(1,4):
            z=target[:,f,2]
            z += spread*active[:,f]*np.minimum(0,np.where(z< -53,-83.,-31.)-z)
        # Leave the thumb and little finger room for their full pads.
        # Bias the interior support toward the line of its own MCP,
        # using only the spare width on the front of a white key.
        inner=target[:,1:4]
        white_surface=smooth((inner[:,:,2]+54.)/12.)
        margin=np.maximum(0.,P/2-np.array([np.ptp(a[:,0]) for a in self.pads[1:4]])/2)
        bias=wp[:,None,0]+base[:,1:4,0]-inner[:,:,0]
        inner[:,:,0]+=spread[:,None]*active[:,1:4]*white_surface*np.clip(bias,-margin,margin)*.5
        # Let idle fingers follow the moving palm in flight. Fade out the
        # posture prior before contact so a held tone or octave stays intact.
        travel = np.zeros(n)
        if n > 1:
            speed = abs(np.gradient(wp[:, 0]) / np.maximum(np.gradient(times), 0.001))
            travel = blur(smooth((speed - 190) / 400))
        relax = travel * (1 - active.max(axis=1)) ** 2
        weight = 0.78 * relax[:, None]
        arch = wp[:, 0, None] + s * np.array([-24.0, 3.0, 27.0, 48.0])
        target[:, 1:, 0] += weight * (arch - target[:, 1:, 0])
        target[:, 1:, 1] += weight * np.maximum(0, 22 - target[:, 1:, 1])
        target[:, 1:, 2] += weight * (
            np.array([-33.0, -39.0, -32.0, -20.0]) - target[:, 1:, 2]
        )
        # Fold a free thumb toward the moving palm before the next strike.
        # Recover a neutral CMC angle when the old bass key is out of reach.
        idle = (1-active[:,0])**2
        wt = idle * travel
        neutral = wp[:,0] - s*48
        target[:,0,0] += .8*wt*(neutral-target[:,0,0])
        target[:,0,1] += wt*np.maximum(0,20-target[:,0,1])
        target[:,0,2] += .55*wt*(-13-target[:,0,2])
        from posture import release_lanes
        floating=release_lanes(self,notes,times,active,wp,root,base,target,steer,space*(1-spread)**2,wide_release)
        if steer is not None:
            target[:,1:] += steer[:,1:] * (1-active[:,1:,None])**2
            # A thumb cannot use the long fingers' vertical escape.
            # Bring it inward by opposition in the moving palm. Reserve
            # wrist clearance before fitting the loaded pads.
            yield_thumb=idle*smooth(steer[:,0,0]/P)
            wp[:,1]+=yield_thumb*P*.25
            wp[:,0]+=yield_thumb*s*P*.25
            flex=np.radians([12.,9.,10.]).cumsum()
            az=s*np.radians([-40.,6.,6.])
            axis=np.stack([np.cos(flex)*np.sin(az),-np.sin(flex),-np.cos(flex)*np.cos(az)],1)
            pad_rest=wp+base[:,0]+rotate(root,(axis*self.length[0]).sum(0))
            pad_rest[:,1]=np.maximum(pad_rest[:,1],P*.5)
            target[:,0]+=yield_thumb[:,None]*(pad_rest-target[:,0])
        # Limit idle tracking in the moving palm frame. A future key
        # across the palm must not pull a resting thumb through it.
        # Release this soft prior for actual underpasses and contacts.
        local=rotate(tr(root),target[:,0]-wp)
        tuck=np.maximum(0.,s*local[:,0]+radial_offset)
        released=(1-smooth(pressed[:,0]/.32))
        unladen=1.-pressed[:,1:].max(1)
        rest=np.maximum(idle,released*unladen)
        target[:,0]-=root[:,:,0]*(s*tuck*rest)[:,None]
        # Soft non-crossing barriers for free long fingers. Keep the thumb free to pass underneath.
        for _ in range(5):
            for f in range(1, 4):
                a = 1 - active[:, f]
                b = 1 - active[:, f + 1]
                deficit = (
                    np.maximum(0, 19 - s * (target[:, f + 1, 0] - target[:, f, 0])) * s
                )
                gain = deficit / np.maximum(a + b, 0.08+.92*rapid_gain)
                target[:, f, 0] -= gain * a
                target[:, f + 1, 0] += gain * b
        # A free digit approaching the back of the keybed must clear raised black caps.
        target[:, :, 1] += (
            (1 - active)
            * np.maximum(0, 17 - target[:, :, 1])
            * smooth((-target[:, :, 2] - 39) / 12)
        )
        floating_hand=np.zeros(n)
        if flight is not None:
            # Rotate the *priors* about the wrist. Targets and the metacarpal
            # bases share that frame before solving, never after contact.
            if flight.shape[1]>3:
                floating_hand=flight[:,5]*(1.-active.max(1))**2
                turn=axisrot(I[2],flight[:,4]) @ axisrot(I[0],flight[:,3])
                root=turn @ root
                base=rotate(root[:,None],palm)
                target+=rotate(turn[:,None]-I,target-wp[:,None])
            wp+=flight[:,:3]
            target+=flight[:,None,:3]
        # A soft thumb-side and MCP/PIP/DIP pose prior, informed by measured proximal and distal links.
        ref = np.broadcast_to(
            np.radians(
                [
                    [18, 8, 10, -42, 36],
                    [-5, 49, 30, 0, 0],
                    [-6, 49, 30, 2, 0],
                    [-3, 46, 32, 6, 0],
                    [2, 44, 28, 14, 0],
                ]
            ),
            (n, 5, 5),
        ).copy()
        loose=ref.copy()
        for i, j in enumerate([0, 5, 10, 15, 20]):
            u = unit(raw[:, j + 1] - raw[:, j])
            v = unit(raw[:, j + 3] - raw[:, j + 2])
            ref[:, i, 0] += 0.22 * (np.arcsin(-u[:, 1]) - ref[:, i, 0])
            ref[:, i, 3] += 0.26 * (
                np.clip(np.arctan2(u[:, 0] * s, -u[:, 2]), -1.3, 1.3) - ref[:, i, 3]
            )
            ref[:, i, 2] += 0.12 * (np.arcsin(-v[:, 1]) - ref[:, i, :3].sum(-1))
        relaxed=np.radians([[6,37,24,-14],[5,40,25,0],[6,39,24,12],[11,32,19,24]])
        ref[:,1:,:4]+=spread[:,None,None]*(relaxed-ref[:,1:,:4])
        # Favour a curved rest shape in joint space. Retain vertical clearance
        # over the key tops while releasing the horizontal tip anchors.
        rest = np.radians([[2,76,45,-14],[1,78,46,-3],[4,73,44,9]])
        ref[:,1:4,:4] += bridge[:,None,None]*(rest-ref[:,1:4,:4])
        ref[:,0,1:3]+=open_hand[:,None]*ref[:,0,1:3]*[1.,2.]
        # Reuse the unloaded curved arch for unused digits within a reach.
        ease=open_hand[:,None,None]*(1-active[:,1:4,None])**2
        ref[:,1:4,1:3]+=ease*(rest[:,1:3]-ref[:,1:4,1:3])
        # While airborne let the fingers curl around the relaxed arch.
        # Keep each measured link, taper to the original pad constraints
        # during approach, and never disturb a loaded or preparing finger.
        air=floating_hand[:,None,None]
        loose[:,1:,0]+=np.radians(5.)
        loose[:,1:,1]+=np.radians(6.)
        ref+=air*(loose-ref)
        q = ref.copy()
        w = wp.copy()
        lo = np.radians([[-12, -12, -8, -92, -22]] + [[-33, 8, 1, -51, 0]] * 4)
        hi = np.radians([[52, 38, 41, 6, 91]] + [[59, 88, 62, 54, 0]] * 4)
        scale = np.radians([[15, 9, 7, 21, 23]] + [[20, 13, 10, 19, 0]] * 4)
        yawChain = np.array([[1, 1, 1], [0, 1, 1]])

        def forward(q):
            pitch = q[:, :, :3].cumsum(2)
            yaw = s * (q[:, :, 3:] @ yawChain)
            c = np.cos(pitch)
            sn = np.sin(pitch)
            r = np.sin(yaw)
            a = np.cos(yaw)
            dirs = np.stack([c * r, -sn, -c * a], -1)
            seg = dirs * self.length
            # Per-link shortest swing. CMC opposition twists about first metacarpal, not a fingertip scale.
            rot = align(unit(self.rel), dirs)
            # Transport the proximal frame down each hinge instead of
            # twisting every phalanx independently toward its world target.
            if it==15 or final_pass:
                for link in (1,2):
                    inherited=rot[:,:,link-1]
                    axis=rotate(inherited,unit(self.rel[:,link]))
                    rot[:,:,link]=align(axis,dirs[:,:,link])@inherited
            twist = -s * np.clip(0.22 * q[:, 0, 4], -0.14, 0.34)
            rot[:, 0] = rot[:, 0] @ axisrot(unit(self.rel[0]), twist[:, None])
            return dirs, seg, root[:, None, None] @ rot

        final_pass=False
        gain_thumb=smooth(pressed[:,0]/.25)
        pad = np.zeros_like(target)
        # Keep the clearance from the first pass on tilted reaches.
        compact=1.-spread
        finger_load=smooth(active.sum(1)-1)
        coupling=np.maximum(gains[0],.45*finger_load)
        for it in range(16):
            dirs, seg, R = forward(q)
            if it in (0, 3, 6, 9, 12, 14, 15):
                for f, pts in enumerate(self.pads):
                    y = R[:, f, -1, 1] @ pts.T
                    p = pts[np.argmin(y, axis=1)]
                    contact = rotate(R[:, f, -1], p)
                    pad[:, f, 1] = contact[:, 1]
                    pad[:, f, 0] = contact[:, 0] * (0.72 if f == 0 else 0.55)
                    pad[:, f, 2] = contact[:, 2] * 0.55
            end = seg.sum(2)
            err = target - (w[:, None] + base + rotate(root[:, None], end) + pad)
            # Analytic derivatives for flexion (MCP/PIP/DIP) and spread, shared translation via Schur complement.

            # use exact derivative even when terminal flexion exceeds 90 degrees
            ang = s * (q[:, :, 3:] @ yawChain)
            ax = np.stack([-np.cos(ang), ang * 0, -np.sin(ang)], -1)
            d = np.cross(ax, seg)
            dp = d[:, :, ::-1].cumsum(2)[:, :, ::-1]
            dy = np.cross(np.array([0.0, -s, 0.0]), seg)
            jac = root[:, None] @ tr(
                np.concatenate(
                    [dp, dy.sum(2, keepdims=True), dy[:, :, 1:].sum(2, keepdims=True)],
                    axis=2,
                )
            )
            # soft constraints: neutral wrist, curved digits, smooth wrist and finger velocity, legal angles
            pref = (ref - q) * 0.86 + (blur(q) - q) * 0.14
            pref[:, 0, 2] += 0.38 * (np.radians(36) - q[:, 0, :3].sum(-1))
            # Couple each free DIP to its PIP. The contact Jacobian takes
            # precedence on an active pad. Keep the thumb IP independent.
            free=(1-active[:,1:])**2
            pref[:,1:,2]+=.45*free*(.61*q[:,1:,1]-q[:,1:,2])
            pref[:,1:,3]-=.38*free*q[:,1:,3]
            pref[:,0,4]+=.18*(1-active[:,0])*(np.radians(34)-q[:,0,4])
            synergy.couple(pref,q,lo,hi,active,coupling)
            stiff = scale[None] ** 2
            conflict=active[:,2]*(1-active[:,1])*active[:,0]*smooth((-q[:,2,3]-.12)/.25)
            conflict*=1-0.2*lean
            pref[:,2,3]*=1-conflict
            pref[:,2,3]-=conflict*q[:,2,3]
            stiff=np.broadcast_to(stiff,q.shape).copy()
            stiff[:,0,3:]/=1+seat[:,None]*3
            stiff[:,2,3]/=1+conflict*17
            var = np.where(
                ((q <= lo + 0.0001) & (pref < 0)) | ((q >= hi - 0.0001) & (pref > 0)),
                stiff * 0.08,
                stiff,
            )
            tol = (1 - active[:, :, None]) * np.array([3.0, 1.1, 3.0]) + np.array(
                [0.8, 0.18, 2.2]
            )
            tol += floating[:,:,None]*[6.,.35,10.]
            tol += air*[13.,11.,17.]
            tol[:,1:] += (spread[:,None,None]*(1-active[:,1:,None])**2
                          * np.array([10.,9.,24.]))
            tol[:,1:,2] += 3*spread[:,None]*active[:,1:]
            # Idle fingertips have no fixed destination on the keybed.
            tol[:,1:] += open_hand[:,None,None]*(1-active[:,1:,None])**2*[12.,1.,1.]
            tol[:,3,2]*=(1-.8*support_grip)
            tol[:,1:4] += bridge[:,None,None]*[18.,.25,65.]
            tol[:,2,2] *= 1-.83*conflict
            tol[:,2,0] *= 1-.37*conflict
            tol[:, 0, 0] *= 1 - 0.65 * wide
            jv = jac * var[:, :, None, :]
            inv = np.linalg.inv(jv @ tr(jac) + tol[..., None] ** 2 * I)
            # active set: if joint would turn beyond limit, temporarily lock it.
            for rep in range(2):
                res = err - rotate(jac, pref)
                W = np.array([9.0, 5.0, 9.0]) ** -2.0
                W = W*(1+support_grip[:,None]*[14.,24.,20.])
                W = W*(1+open_hand[:,None]*[3.,15.,5.])
                W = W*(1+bridge[:,None]*[.5,2.,.9])
                W = W*(1+spread[:,None]*[.25,2.,2.])
                W=W*(1+gains[1][:,None]*[12.,26.,22.])
                dw = rotate(
                    np.linalg.inv(inv.sum(1) + I * W[:,None,:]),
                    rotate(inv, res).sum(1) + W * (0.6 * wp + 0.4 * blur(w) - w),
                )
                dq = pref + rotate(tr(jv), rotate(inv, res - dw[:, None]))
                if not rep:
                    hit = (q + dq < lo) | (q + dq > hi)
                    pref = np.where(hit, np.clip(q + dq, lo, hi) - q, pref)
                    jv = jac * np.where(hit, 0.0, var)[:, :, None, :]
                    inv = np.linalg.inv(jv @ tr(jac) + tol[..., None] ** 2 * I)
            q = np.clip(q + np.clip(dq, -0.38, 0.38) * 0.8, lo, hi)
            # A free fingertip must not curl back into the palm to track
            # an obsolete target. Bound cumulative flexion, keeping lengths.
            excess = np.maximum(0,q[:,1:,:3].sum(2)-np.radians(143))
            q[:,1:,2] = np.maximum(lo[1:,2], q[:,1:,2]-excess*(1-active[:,1:]))
            # At large spreads keep the idle metacarpal from turning
            # perpendicular to the palm. Blend out through the downstroke.
            limit = np.radians(-68-24*gain_thumb)
            q[:,0,3] = np.maximum(q[:,0,3],limit)
            w += np.clip(dw, -6, 6) * 0.8
        final_pass=True
        from posture import arch
        arch(self,q,w,root,base,active,spread,lo,hi,forward)
        from posture import apron
        apron(self,q,root,base,w,pitches,np.maximum(spread,wide_release.max(1)),lo,hi,forward)
        # A free fingertip in its release tail can still pull the solution
        # away from a held key. Fit residual vertical error on loaded fingers
        # only, using actual distal support points and bounded flexion. Avoid
        # disturbing the spread or borrowing range from a neighbouring finger.
        # Clear the inner edge of the fifth finger's middle phalanx.
        # Distribute flexion and restore pad height in the support pass below.
        bend = 0.19*lean*close
        q[:,4,2]=np.minimum(q[:,4,2]+bend,hi[4,2])
        q[:,4,1]=np.minimum(q[:,4,1]+.4*bend,hi[4,1])
        q[:,4,0]=np.maximum(q[:,4,0]-.48*bend,lo[4,0])
        # Keep the thumb flank off the neighbouring white key. Fit a
        # small yaw correction against the actual distal surface, then
        # restore support height with the usual loaded-finger pass.
        flank=np.maximum(open_hand,seat)
        ids=np.flatnonzero((flank>0)&(pressed[:,0]>.42)&(pitches[:,0]!=0))
        if len(ids):
            from posture import thumb_flank
            thumb_flank(self,w,q,root,base,pitches,ids,flank,lo,hi,forward)
        for step in range(5):
            if step==2 and len(ids):
                thumb_flank(self,w,q,root,base,pitches,ids,flank,lo,hi,forward)
            dirs, seg, R = forward(q)
            end_world = w[:,None] + base + rotate(root[:,None],seg.sum(2))
            for f,pts in enumerate(self.pads):
                rows = np.flatnonzero((pressed[:,f]>.42)&(pitches[:,f]!=0))
                if not len(rows):continue
                y = R[rows,f,-1,1] @ pts.T
                bottom = pts[y.argmin(1)]
                support = rotate(R[rows,f,-1],bottom)
                residual = height[rows,f]-end_world[rows,f,1]-support[:,1]
                use = np.where(abs(residual)>.16)[0]
                if not len(use):continue
                rows = rows[use]
                angles = s*(q[rows,f,3:] @ yawChain)
                ax = np.stack([-np.cos(angles),angles*0,-np.sin(angles)],-1)
                dp = np.cross(ax,seg[rows,f])
                dp = dp[:,::-1].cumsum(1)[:,::-1]
                jac = (root[rows,None,1] * dp).sum(2)
                change = np.sign(residual[use,None])*jac
                joint = q[rows,f,:3]
                jac = np.where(((joint<=lo[f,:3]+.0001)&(change<0))|
                               ((joint>=hi[f,:3]-.0001)&(change>0)),0,jac)
                inc = residual[use,None]*jac/((jac*jac).sum(1,keepdims=True)+18.)
                q[rows,f,:3] = np.clip(joint+np.clip(.85*inc,-.035,.035),lo[f,:3],hi[f,:3])
        dirs, seg, R = forward(q)
        # An unused inner digit naturally shares its two neighbours'
        # orientation, even outside sustained four-note chords.
        synergy.follow(q,w,root,base,active,(1.-gains[0])*compact,lo,hi,forward)
        from posture import separate
        separate(self,q,root,base,active,lo,hi,forward)
        # A lane correction in joint space can put the tip of a long
        # finger outside its two supports. Recheck actual FK positions.
        synergy.inside(q,root,base,active,lo,hi,forward,s,compact)
        # Ease the two outer fingers back as a pair after an isolated
        # bass release. Never change an active or preparing pad.
        outer=q[:,3:,:4].copy()
        rest=outer.copy()
        for _ in range(5):
            rest=blur(rest)
        free_tail=(1-smooth(pressed[:,3:]/.14))*np.sqrt(np.maximum(0,1-active[:,3:]))
        weight=free_tail*space[:,None]*active[:,0,None]*active[:,2,None]
        previous=np.concatenate((outer[:1],outer[:-1]))
        # A little finger leaving a bass note can lag the fourth finger.
        # On approach, retain the look-ahead instead of the previous pose.
        tail=np.zeros(n)
        for e in notes:
            if e["f"]==5 and not e.get("glide") and times[0]-.12<e["b"]<=times[-1]:
                tail=np.maximum(tail,smooth((times-e["b"])/.018)*smooth((e["b"]+.10-times)/.052))
        rest[:,1]+=tail[:,None]*.28*(previous[:,1]-rest[:,1])
        q[:,3:,:4]+=weight[:,:,None]*.90*(rest-outer)
        synergy.follow(q,w,root,base,active,gains[0],lo,hi,forward)
        synergy.passage(q,notes,times,s,active,lo)
        synergy.clear_ring(q,notes,times,lo,hi)
        transitions.relax(q,notes,times,active,lo,hi)
        # A tip target is not a guarantee about the realised posture.
        # Inspect the solved thumb in the palm frame. For a free digit
        # approaching the palm midline, blend back along the CMC/MCP
        # chain, with actual key contact and underpasses taking priority.
        _,seg,_=forward(q)
        across=s*(seg[:,0,:,0].sum(1)+self.b[0,0,0])
        risk=smooth((across+radial_offset)/radial_offset)
        restore=risk*np.maximum(idle, released*unladen*(1-gain_thumb))
        thumb=q[:,0,3:]
        rest_thumb=np.minimum(thumb, np.radians([-42.,36.]))
        thumb+=restore[:,None]*(rest_thumb-thumb)
        # Avoid pushing the pad lower as an unloaded thumb unfolds.
        q[:,0,0]-=restore*np.maximum(0.,q[:,0,0]-ref[:,0,0])
        # In this palm basis positive pitch points toward the palm.
        # Constrain cumulative CMC/MCP/IP directions, not world Y.
        # The activation envelope frees the chain for contact/underpass.
        pitch=q[:,0,:3]
        flex=np.cumsum(pitch,axis=1)
        correction=np.maximum.accumulate(np.maximum(-flex,0),axis=1)
        pitch+=idle[:,None]*np.diff(correction,axis=1,prepend=0.)
        np.clip(pitch,lo[0,:3],hi[0,:3],out=pitch)
        # Fold at the base instead of driving the proximal phalanx
        # laterally through the thenar web. Use the unloaded opposition
        # prior, not the loaded thumb's full range. Redistribute flexion
        # around the length-weighted inclination, preserving pad depth.
        opposition=q[:,0,4]
        neutral=loose[:,0,4]
        fold=idle*smooth(opposition/neutral)
        opposition-=idle*np.maximum(0.,opposition-neutral)
        angles=pitch.cumsum(1)
        slope=np.sin(angles)
        average=np.average(slope,axis=1,weights=self.length[0,:,0])
        slope+=.5*fold[:,None]*(average[:,None]-slope)
        shared=np.arcsin(np.clip(slope,-1.,1.))
        # Only idle chains inside the monotone branch are candidates.
        adjust=(angles.max(1)<np.pi/2)&(fold>0)
        pitch[adjust]=np.clip(np.diff(shared[adjust],axis=1,prepend=0.),lo[0,:3],hi[0,:3])
        dirs,seg,R=forward(q)
        local = (
            tr(
                np.concatenate(
                    [
                        np.broadcast_to(root[:, None, None], (n, 5, 1, 3, 3)),
                        R[:, :, :2],
                    ],
                    axis=2,
                )
            )
            @ R
        )
        return (
            w,
            np.concatenate([root[:, None], local.reshape(n, 15, 3, 3),cup], axis=1),
            q,
            pitches,
        )

    def skin(self, w, rots, bones_only=False):
        n = len(w)
        mats = [rots[:, 0]]
        pos = [w]
        for b in range(1, 21):
            i = int(self.parents[b])
            idx = b - 1
            mats.append(
                mats[i] @ rots[:, 1 + idx // 4 * 3 + idx % 4]
                if idx % 4 < 3
                else mats[i]
            )
            offset=self.j[b]-self.j[i]
            if b in (13,17) and rots.shape[1]>=18:
                offset=rotate(rots[:,16+(b==17)],offset)
            pos.append(pos[i]+rotate(mats[i],offset))
        if bones_only:
            return np.stack(pos, 1)
        out = np.zeros((n, len(self.v), 3))
        for k, (r, p) in enumerate(zip(mats, pos)):
            ids = np.where(self.w[:, k] > 0)[0]
            out[:, ids] += ((self.v[ids] - self.j[k]) @ tr(r) + p[:, None]) * self.w[
                ids, k, None
            ]
        for b,ids,radius in self.hinges:
            v=out[:,ids]-pos[b][:,None]
            amount=np.clip(radius[None,:,None]/np.maximum(norm(v),1e-7)-1.,0,.28)
            out[:,ids]+=v*amount*.74
        self.web.apply(out)
        # Side-specific corrections only on wide, abducted poses. Apply in
        # first-metacarpal space. Excludes pad, wrist seam and web controls.
        patch = self.thumb_patch
        if len(patch):
            span = np.linalg.norm(pos[2]-pos[5],axis=1)
            reach = np.linalg.norm(pos[4]-pos[20],axis=1)
            gain = smooth((span-49.)/23.) * smooth((reach-136.)/30.)
            out[:,patch[:,0].astype(int)] += gain[:,None,None]*(patch[:,1:] @ tr(mats[1]))
        return out, np.stack(pos, 1)
