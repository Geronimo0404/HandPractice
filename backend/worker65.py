"""One score per child process, newline-delimited local pipe, no disk cache."""
import sys, json, base64, contextlib, traceback
from pathlib import Path

# Windows embedded Python uses python312._pth, not the script directory.
sys.path.insert(0, str(Path(__file__).resolve().parent))

def send(**message):
    print(json.dumps(message,ensure_ascii=True,allow_nan=False,separators=(',',':')),
          file=sys.__stdout__,flush=True)

def render_block(plan, span, report):
    """A failed solve cannot invalidate the parsed score or later tiles."""
    try:
        return plan.render(*span, report)
    except (BrokenPipeError, MemoryError):
        raise
    except Exception as exc:
        reason = f"{type(exc).__name__}: {exc}"[:400]
    lo, hi = span
    out = dict(begin=lo, last=hi, paths={}, failed=[], warnings=[], stats={},
               checked=0, collision={}, handErrors={})
    hands = list(plan.agents)
    if len(hands)==1:
        out['handErrors'][hands[0]]=reason
        return out

    # Retry a failed paired solve in isolation to salvage the unaffected
    # side. Use private contact dictionaries, never reassign notes/hands.
    import copy
    for h in hands:
        try:
            one = copy.copy(plan)
            one.agents = {h:plan.agents[h]}
            one.contacts = {h:[dict(e) for e in plan.contacts[h]]}
            one.raw = {h:dict(plan.raw[h])}
            one.rigs = {h:plan.rigs[h]}
            part = one.render(lo, hi, report)
            out['paths'][h] = part['paths'][h]
            out['stats'].update(part['stats'])
            out['warnings'].extend(part['warnings'])
            out['checked'] += part['checked']
            out['failed'].extend(part['failed'])
            if part.get('invalidIntervals'):out.setdefault('invalidIntervals',{}).update(part['invalidIntervals'])
        except (BrokenPipeError, MemoryError):
            raise
        except Exception as exc:
            out['handErrors'][h]=f"{type(exc).__name__}: {exc}"[:400]
    if not out['handErrors']:
        # Neither hand was isolated as the cause. Two independently valid
        # passes cannot certify a jointly failed crossing.
        out['handErrors']={h:reason for h in hands}
        out['paths'].clear()
    return out


def run():
    req=json.loads(sys.stdin.buffer.readline())
    def report(name,a=None,b=None):
        send(phase=name,completed=int(a) if a is not None else None,total=int(b) if b else None)
    if '_motion' in req:
        report('加载乐谱和动画')
        from planner import Note,solve,np
        from motion import MotionPlan
        seed=req['_motion']
        notes=[Note(**n) for n in seed['notes']]
        resolved={id(n):f for n,f in zip(notes,seed['fingers']) if f}
        agents,_=solve(notes,stream=True,resolved=resolved)
        spans=req['blocks']
        plan=MotionPlan(agents,seed['contacts'],np.asarray(req['times']),{},False,True)
    else:
        report('解析乐谱')
        from sections import section, compile_score
    
        data=base64.b64decode(req['file'],validate=True)
        interval=req.get('interval')
        if req.get('inspect'):
            send(header=section(data))
            return
        if interval:data=section(data,interval)
        plan=compile_score(data,req.get('changes',{}),deferred=True,progress=report)
        if req.get("mscz"):
            plan.data['warnings'].append([0,"MSCZ 试读，部分表情、连奏、踏板及跨谱表记号可能不同"])
        spans=plan.blocks(352)
        plan.data.update(offset=int(interval[0])-1 if isinstance(interval,list) else 0,
                         blocks=spans,hands=list(plan.agents))
        if req.get('_seed'):
            from dataclasses import asdict
            notes=next(iter(plan.agents.values())).song.notes
            seed=dict(notes=[asdict(n) for n in notes],contacts=plan.contacts,
                      fingers=[plan.agents[n.hand].fingering.get(id(n)) for n in notes])
            send(header=plan.data,seed=seed)
        else:send(header=plan.data)
    for _ in spans:
        send(nextBlock=True)
        line=sys.stdin.buffer.readline()
        if not line:return
        i=int(line)
        if i<0:return
        block=render_block(plan,spans[i],report)
        # Bad numeric output on one side must not break the JSON pipe.
        for h,rows in list(block["paths"].items()):
            try:
                json.dumps([rows, block["stats"].get(h)],allow_nan=False)
            except (TypeError,ValueError) as exc:
                block.setdefault("handErrors",{})[h]=str(exc)
                del block["paths"][h]
                block["stats"].pop(h,None)
        send(block=i,data=block)

if __name__=='__main__':
    try:
        with contextlib.redirect_stdout(sys.stderr):
            run()
    except BrokenPipeError:
        import os
        os._exit(1)
    except Exception as exc:
        if not isinstance(exc,ValueError):traceback.print_exc()
        send(error=str(exc) or '未支持的乐谱结构')
