"""Narrow phase for two skinned GNM surfaces, in world millimetres."""
import numpy as np
from rig import ASSET

FACES={h:np.array(ASSET[h]['arm']['tri']).reshape(-1,3) for h in 'LR'}


def edge_face(first,second):
    # Non-coplanar edge/triangle intersections. All three edges at once.
    a,b,c=second.transpose(1,0,2)
    n=np.cross(b-a,c-a)
    side=np.einsum('ijk,ik->ij',first-a[:,None],n)
    i,k=np.where((side*np.roll(side,-1,1)<=0)&(abs(side-np.roll(side,-1,1))>1e-9))
    if not len(i):return False
    u=side[i,k]/(side[i,k]-side[i,(k+1)%3])
    start=first[i,k]
    hit=start+u[:,None]*(first[i,(k+1)%3]-start)
    v=second[i]
    inward=np.cross(np.roll(v,-1,1)-v,hit[:,None]-v)
    return (np.einsum('ijk,ik->ij',inward,n[i])>=-1e-7).all(1).any()


def intersects(left,right):
    low=np.maximum(left.min(0),right.min(0))
    high=np.minimum(left.max(0),right.max(0))
    if (low>high).any():return False
    # Prune triangles against the actual 3D overlap box, then pair
    # candidates in small tiles so memory stays bounded at deep crossings.
    def candidates(v,faces):
        outside=(v<low).astype('int8')-(v>high).astype('int8')
        mark=outside[faces]
        keep=~(abs(mark[:,0]+mark[:,1]+mark[:,2])==3).any(1)
        tri=v[faces[keep]]
        return tri,tri.min(1),tri.max(1)
    l,a,b=candidates(left,FACES['L'])
    r,c,d=candidates(right,FACES['R'])
    if not len(l) or not len(r):return False
    for s in range(0,len(l),64):
        sl=slice(s,s+64)
        mask=(a[sl,None,0]<=d[:,0])&(b[sl,None,0]>=c[:,0])
        for k in [1,2]:
            mask&=(a[sl,None,k]<=d[:,k])&(b[sl,None,k]>=c[:,k])
        i,j=np.where(mask)
        if len(i) and (edge_face(l[s+i],r[j]) or edge_face(r[j],l[s+i])):return True
    return False


class FingerSurfaces:
    """Disjoint digit triangles. Do not classify the connecting web as penetration."""

    def __init__(self, rig):
        tri = np.asarray(ASSET[rig.h]["tri"]).reshape(-1, 3)
        labels = (rig.ids[tri] - 1) // 4
        self.groups = []
        for finger in range(5):
            faces = tri[(labels == finger).all(axis=1)]
            ids, local = np.unique(faces.ravel(), return_inverse=True)
            self.groups.append((ids, local.reshape(-1, 3)))

        # Disjoint regions exclude the web shared by the thumb and palm.
        # Use the same deformed vertices and exact triangle test as for digits.
        ids=rig.ids[tri]
        tip=((ids==2)|(ids==3)).all(axis=1)
        palm=np.isin(ids,[0,1,5,9,13,17]).all(axis=1)
        for region in (tip,palm):
            idx,local=np.unique(tri[region].ravel(),return_inverse=True)
            self.groups.append((idx,local.reshape(-1,3)))
        self.pairs=[(i,i+1) for i in range(4)]
        self.pairs.extend((i,j) for i in range(5) for j in range(i+2,5))
        self.pairs.append((5,6))
        self.messages=[f"{i+1}、{j+1} 指网格相交" for i,j in self.pairs[:-1]]
        self.messages.append("拇指与手掌网格相交")

    @staticmethod
    def overlap(a, b, fa, fb):
        low = np.maximum(a.min(0), b.min(0))
        high = np.minimum(a.max(0), b.max(0))
        if (low >= high).any():
            return False

        def cut(v, f):
            outside = (v < low).astype('int8') - (v > high).astype('int8')
            i,j,k = f.T
            keep = ~(abs(outside[i]+outside[j]+outside[k]) == 3).any(1)
            t = v[f[keep]]
            return t,t.min(1),t.max(1)

        x,l1,h1 = cut(a,fa)
        y,l2,h2 = cut(b,fb)
        if not len(x) or not len(y):
            return False
        for start in range(0,len(x),64):
            sl = slice(start,start+64)
            pairs = (l1[sl,None,0] <= h2[:,0]) & (h1[sl,None,0] >= l2[:,0])
            for k in (1,2):
                pairs &= (l1[sl,None,k] <= h2[:,k]) & (h1[sl,None,k] >= l2[:,k])
            i,j = np.where(pairs)
            if len(i):
                left,right = x[start+i], y[j]
                if edge_face(left,right) or edge_face(right,left):
                    return True
        return False

    def find(self, v, root, full=False):
        # The first four columns preserve the adjacent-only API.
        pairs=self.pairs if full else self.pairs[:4]
        result=np.zeros((len(v),len(pairs)),dtype=bool)
        local=v @ root
        parts=[]
        for ids,faces in self.groups[:7 if full else 5]:
            p=local[:,ids]
            parts.append((p,faces,p.min(1),p.max(1)))
        axes=np.array([[1,.45,0],[1,-.45,0],[1,0,.45],[1,0,-.45],
                       [1,1,0],[1,-1,0],[1,0,1],[1,0,-1]])
        for col,(l,r) in enumerate(pairs):
            a,fa,la,ha=parts[l]
            b,fb,lb,hb=parts[r]
            rows=np.flatnonzero(((la<hb)&(lb<ha)).all(1))
            if not len(rows):continue
            x=a[rows] @ axes.T
            y=b[rows] @ axes.T
            rows=rows[((x.min(1)<y.max(1)) & (y.min(1)<x.max(1))).all(1)]
            for i in rows:
                result[i,col]=self.overlap(a[i],b[i],fa,fb)
        return result
