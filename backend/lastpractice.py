"""Per-score local practice, independent of exported .xmlhp files and localhost ports."""
from pathlib import Path
import base64, time, re, hashlib, json, os, tempfile, threading, zlib, math

ROOT=Path(os.getenv("LOCALAPPDATA") or Path.home()/".local/share")/"HandPractice"/"LastPractice"
ENGINE="0.7.0.17/1"
lock=threading.RLock()
active=active_piece=None
LIMIT=512*1024**2
serial=-1

def pack(obj):
    return json.dumps(obj,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()

def write(path,data):
    path.parent.mkdir(exist_ok=True,parents=True)
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as out:
        tmp=Path(out.name)
        try:
            out.write(data)
        except Exception:
            out.close()
            tmp.unlink(missing_ok=True)
            raise
    try:os.replace(tmp,path)
    finally:tmp.unlink(missing_ok=True)

def signature(source,header):
    # Hash the resolved plan too: automatic fingers, timeline and block layout.
    key=hashlib.sha256(ENGINE.encode())
    for part in (source['file'].encode(),pack(source['changes']),pack(source['interval']),header):
        key.update(part)
    return key.hexdigest()

def validate(p):
    if not (0<=p['time']<=480 and 0<p['rate']<=100000 and p['view'] in (0,1)
            and all(type(p['enabled'][h]) is bool for h in 'LR') and any(p['enabled'][h] for h in 'LR')):
        raise ValueError("练习状态无效")
    pair=p.get('loop')
    if pair is not None and not (len(pair)==2 and 0<=pair[0]<pair[1]<=480.001):
        raise ValueError("练习区间无效")
    return p

def piece_id(source):
    # Song identity is independent of its display name and editable fingering.
    if 'example' in source:return 'AMinor'
    key=hashlib.sha256(base64.b64decode(source['file'],validate=True))
    key.update(pack(source.get('interval','all')))
    return key.hexdigest()

def directory(piece):
    if not isinstance(piece,str) or not re.fullmatch(r'AMinor|[a-f0-9]{64}',piece):
        raise ValueError("曲目不存在")
    return ROOT/'pieces'/piece

def read_record(folder):
    digest,body=(folder/'last.json').read_bytes().split(b'\n',1)
    if hashlib.sha256(body).hexdigest().encode()!=digest:raise ValueError('练习文件不完整')
    record=json.loads(body)
    if record['schema']!=1:raise ValueError('练习格式不兼容')
    where=folder/'position.json'
    if where.exists():
        try:
            saved=json.loads(where.read_bytes())
            if saved['id']==record['id']:record['practice']=validate(saved['practice'])
        except (ValueError,KeyError,TypeError,OSError,OverflowError):pass
    validate(record['practice'])
    return record

def index():
    path=ROOT/'pieces.json'
    if path.is_file():
        result=json.loads(path.read_bytes())
        if not (ROOT/'demo-removed').exists():result.setdefault('AMinor',demo_entry())
        return result
    result={}
    # One-time migration of a 0.7.1.1 import. Blocks keep the same signatures.
    if (ROOT/'last.json').is_file():
        try:
            r=read_record(ROOT)
            src=r['source']
            if 'file' in src:
                piece=piece_id(src)
                folder=directory(piece)
                hit=read_plan(src,src['name'].lower().endswith('.mscz'),ROOT)
                title=(hit[0].get('title') if hit else '') or Path(src['name']).stem
                sig=signature(src,pack(hit[0])) if hit else ''
                if hit:write(folder/'last.plan',(ROOT/'last.plan').read_bytes())
                save_record(folder,r)
                result[piece]=dict(title=title,alias='',sig=sig,used=time.time_ns())
        except (ValueError,TypeError,KeyError,OSError):pass
    if not (ROOT/'demo-removed').exists():result.setdefault('AMinor',demo_entry())
    write(path,pack(result))
    return result

def save_record(folder,r):
    body=pack(r)
    write(folder/'last.json',hashlib.sha256(body).hexdigest().encode()+b'\n'+body)

def demo_entry():
    return dict(title='A 小调练习',alias='',sig='builtin',used=0,pinned=True)

def ordered(items):
    return sorted(items,key=lambda k:items[k]['used'],reverse=True)

def summary(k,entry):
    return dict(piece=k,title=entry['alias'] or entry['title'],alias=entry['alias'],
                pinned=entry.get('pinned',k=='AMinor'),demo=k=='AMinor')

def prune(items,keep):
    # Only evict reproducible motion/plan data. A record includes user edits.
    owners={v['sig']:k for k,v in items.items() if v['sig']}
    sizes={}
    candidates=[]
    for path in (ROOT/'blocks').glob('*.tile'):
        piece=owners.get(path.name.partition('-')[0])
        if piece is None:
            path.unlink(missing_ok=True)
        else:
            sizes[path]=path.stat().st_size
            if piece!=keep:candidates.append((items[piece]['used'],0,path))
    for piece in items:
        path=directory(piece)/'last.plan'
        if path.is_file():
            sizes[path]=path.stat().st_size
            if piece!=keep:candidates.append((items[piece]['used'],1,path))
    total=sum(sizes.values())
    for _,_,path in sorted(candidates):
        if total<=LIMIT:break
        path.unlink(missing_ok=True)
        total-=sizes[path]

def catalog(req):
    global active,active_piece,serial
    with lock:
        items=index()
        cmd=req.get('action','list')
        if cmd=='list':
            return dict(items=[summary(k,items[k]) for k in sorted(ordered(items),key=lambda k:not items[k].get('pinned',k=='AMinor'))])
        k=req.get('piece')
        folder=directory(k)
        if k not in items:raise ValueError('曲目不存在')
        if cmd=='pin':
            if type(req.get('pinned')) is not bool:raise ValueError('置顶状态无效')
            items[k]['pinned']=req['pinned']
            write(ROOT/'pieces.json',pack(items))
            return summary(k,items[k])
        if cmd=='rename':
            name=clean(req.get('title'))
            if not name:raise ValueError('请输入曲名')
            items[k]['alias']=name
            write(ROOT/'pieces.json',pack(items))
            return summary(k,items[k])
        if cmd=='remove':
            if active_piece==k:active=active_piece=None;serial=-1
            if k=='AMinor':write(ROOT/'demo-removed',b'1')
            del items[k]
            write(ROOT/'pieces.json',pack(items))
            for file in ('last.json','last.plan','position.json'):
                (folder/file).unlink(missing_ok=True)
            try:folder.rmdir()
            except OSError:pass
            prune(items,active_piece)
            return dict(removed=True)
        raise ValueError('未知曲目操作')

def clean(title):
    return title.strip()[:120] if isinstance(title,str) else ''

def remember(job,state,title='',alias=''):
    global active,active_piece,serial
    with lock:
        items=index()
        piece=piece_id(job.source)
        folder=directory(piece)
        r=dict(schema=1,source=job.source,id=job.key,practice=validate(state))
        entry=items.get(piece,{})
        label=title.strip() if isinstance(title,str) else ''
        label=label or getattr(job,'header',{}).get('title') or Path(job.source.get('name','乐谱')).stem
        items[piece]=dict(title=label,alias=entry.get('alias') or clean(alias),
                          sig=job.signature,used=time.time_ns(),pinned=entry.get('pinned',piece=='AMinor'))
        if piece=='AMinor':(ROOT/'demo-removed').unlink(missing_ok=True)
        save_record(folder,r)
        save_plan(job)
        write(ROOT/'pieces.json',pack(items))
        active,active_piece,serial=job.key,piece,-1
        try:prune(items,piece)
        except OSError:pass
        return dict(id=active,**summary(piece,items[piece]))

def checkpoint(req):
    global serial
    with lock:
        if not active or req.get('id')!=active or req['seq']<=serial:
            return dict(saved=False)
        validate(req['practice'])
        write(directory(active_piece)/'position.json',pack(req))
        serial=req['seq']
        return dict(saved=True)

def resume(piece=None):
    with lock:
        items=index()
        if piece is None:
            if not items:return dict(empty=True)
            piece=ordered(items)[0]
        if piece not in items:
            raise ValueError('练习记录不存在')
        if piece=='AMinor' and not (directory(piece)/'last.json').exists():return {}
        r=read_record(directory(piece))
        if piece_id(r['source'])!=piece:raise ValueError('练习记录不匹配')
        return dict(source=r['source'],practice=r['practice'],**summary(piece,items[piece]))

def tile(sig,i):
    return ROOT/'blocks'/f'{sig}-{i}.tile'

def cached(sig,i,span,hands):
    try:
        path=tile(sig,i)
        if not path.is_file() or path.stat().st_size>4_000_000:return None
        payload=path.read_bytes()
        if hashlib.sha256(payload[32:]).digest()!=payload[:32]:return None
        sk,k,b=json.loads(zlib.decompress(payload[32:]))
        if sk!=sig or k!=i or (b['begin'],b['last'])!=tuple(span):return None
        # Old failed tiles only contain whole-note IDs. Refresh just those
        # tiles; unaffected cached blocks and the global fingering stay valid.
        if b.get('failed') and not b.get('invalidIntervals'):return None
        for h in hands:
            rows=b['paths'][h]
            if len(rows)!=span[1]-span[0]+1 or any(len(row)!=91 or not all(map(math.isfinite,row)) for row in rows):
                return None
        return dict(block=i,data=b,cached=True)
    except (OSError,ValueError,KeyError,IndexError,TypeError,zlib.error,OverflowError):
        return None

def trim_cache():
    with lock:
        try:prune(index(),active_piece)
        except OSError:pass

def save_tile(job,msg):
    b=msg['data']
    if msg.get('cached') or b.get('handErrors') or any(h not in b['paths'] for h in job.header['hands']):return
    # Per-note rejections travel with the frames and are re-applied on load.
    try:
        i=msg['block']
        payload=zlib.compress(pack([job.signature,i,b]),1)
        with lock:
            if active==job.key:
                write(tile(job.signature,i),hashlib.sha256(payload).digest()+payload)
    except (ValueError,OSError):pass  # A cache miss is always recoverable.


# Keep one validated plan beside the existing practice and per-block files.
# Header includes the notation, source links, dynamics, timeline and spans.
# Only data (never executable Python objects) crosses this boundary.
def plan_key(source,mscz):
    return hashlib.sha256(pack([ENGINE,mscz,source])).digest()

def save_plan(job):
    if getattr(job,'seed',None) is None or job.restored:return
    try:
        data=zlib.compress(pack([job.signature,job.header,job.seed]),1)
        key=plan_key(job.source,job.mscz)
        write(directory(piece_id(job.source))/'last.plan',key+hashlib.sha256(key+data).digest()+data)
    except (OSError,ValueError,TypeError):pass

def read_plan(source,mscz,folder=None):
    try:
        path=(folder or directory(piece_id(source)))/'last.plan'
        if not path.is_file() or path.stat().st_size>64*1024**2:return
        key=plan_key(source,mscz)
        payload=path.read_bytes()
        if payload[:32]!=key or hashlib.sha256(key+payload[64:]).digest()!=payload[32:64]:return
        stream=zlib.decompressobj()
        body=stream.decompress(payload[64:],192*1024**2)
        if not stream.eof or stream.unused_data:return
        sig,h,seed=json.loads(body)
        if sig!=signature(source,pack(h)):return
        times=h['times']
        if not times or not all(math.isfinite(x) for x in times):return
        if any(a>=b for a,b in zip(times,times[1:])):return
        end=0
        for a,b in h['blocks']:
            if a!=end or not a<b<len(times):return
            end=b
        if end!=len(times)-1 or not h['blocks']:return
        if not seed['notes'] or len(seed['notes'])!=len(seed['fingers']):return
        if set(h['hands'])!=set(seed['contacts']):return
        return h,seed
    except (OSError,ValueError,KeyError,IndexError,TypeError,OverflowError,zlib.error,RecursionError):
        return
