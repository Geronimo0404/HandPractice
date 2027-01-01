"""Local cloth-style stretch constraints for the thumb-index fold, in mm.

Post-skinning Jacobi projection. One free ring and one anchored ring outside
the original monitoring region. No change to joint, finger-pad or bone data.
The matching WebPatch in ui/stage.js also runs between animation samples.
"""
import numpy as np


class WebPatch:
    def __init__(self, mesh, rest):
        self.valid = bool(mesh.get("webTri"))
        if not self.valid:
            return
        marked = np.unique(mesh['webTri'])
        faces = np.array(mesh['tri']).reshape(-1, 3)
        gain = np.zeros(len(rest))
        gain[np.unique(faces[np.isin(faces,marked).any(axis=1)])] = .45
        gain[marked] = 1.
        local = faces[(gain[faces]>0).any(axis=1)]
        self.nodes, tri = np.unique(local.ravel(),return_inverse=True)
        self.tri = tri.reshape(-1,3)
        a,b,c = self.tri.T
        self.edges = np.unique(np.sort(np.stack((np.r_[a,b,c],np.r_[b,c,a]),1),axis=1),axis=0)
        i,j = self.edges.T
        x = rest[self.nodes]
        self.length = np.linalg.norm(x[i]-x[j],axis=1)
        self.area = np.linalg.norm(np.cross(x[b]-x[a],x[c]-x[a]),axis=1)
        self.gain = gain[self.nodes]
        weights = np.maximum(.8,self.length)**-1.8
        self.scale = self.gain / np.bincount(self.edges.ravel(),weights=np.repeat(weights,2))
        self.mix = np.zeros((len(x),len(i)))
        self.mix[i,np.arange(len(i))] = weights
        self.mix[j,np.arange(len(j))] = -weights
        self.mix *= (1.16*self.scale)[:,None]

    def apply(self, out):
        if not self.valid:
            return
        rest = out[:,self.nodes].copy()
        x = rest.copy()
        i,j = self.edges.T
        a,b,c = self.tri.T
        for step in range(5):
            delta = x[:,j]-x[:,i]
            length = np.linalg.norm(delta,axis=2)
            fix = (length-np.clip(length,.79*self.length,1.23*self.length))/np.maximum(length,1e-8)
            vec = delta * fix[:,:,None]
            move = (self.mix @ vec.transpose(1,0,2).reshape(len(i),-1)).reshape(len(x[0]),len(x),3).transpose(1,0,2)
            ab = x[:,b]-x[:,a]
            ac = x[:,c]-x[:,a]
            n = np.cross(ab,ac)
            area = np.linalg.norm(n,axis=2)
            fi,ti = np.where(area < .44*self.area)
            if len(fi):
                normal = n[fi,ti]/np.maximum(area[fi,ti,None],1e-8)
                gb = np.cross(ac[fi,ti],normal)
                gc = np.cross(normal,ab[fi,ti])
                ga = -gb-gc
                corr = .7*(.44*self.area[ti]-area[fi,ti])/np.maximum(
                    (ga*ga+gb*gb+gc*gc).sum(1),1e-8)
                for idx,grad in ((a,ga),(b,gb),(c,gc)):
                    np.add.at(move, (fi,idx[ti]),grad*(corr*self.gain[idx[ti]])[:,None])
            offset = .96*(x-rest)+move
            x = rest + offset*np.minimum(1.,3./np.maximum(np.linalg.norm(offset,axis=2,keepdims=True),1e-8))
        out[:,self.nodes] = x
