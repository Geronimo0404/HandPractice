"""Offline preprocessing for the GNM skin, in rest-space millimetres."""
import numpy as np


def condition(mesh):
    vertices = np.array(mesh["v"]).reshape(-1, 3)
    weights = np.zeros((len(vertices),21))
    for i,b,w in mesh["w"]:
        weights[i,b]=w
    weights/=weights.sum(1)[:,None]
    faces=np.array(mesh["tri"]).reshape(-1,3)
    # Select the web from original influences and freeze the diagnostic
    # region across versions so different blends have comparable statistics.
    web=(weights[:,1:5].sum(1)>0)&(weights[:,5:9].sum(1)>0)
    sample=faces[web[faces].any(1)]
    edges=np.unique(np.sort(np.vstack([faces[:,[0,1]],faces[:,[1,2]],faces[:,[0,2]]]),axis=1),axis=0)
    mask=np.zeros(len(vertices))
    ids=np.unique(sample)
    mask[ids]=1
    for ring in range(4):
        adjacent=np.unique(edges[mask[edges].any(1)])
        mask[adjacent]=np.maximum(mask[adjacent],.90-ring*.23)
    # Protect distal segments and the contact pads.
    mask[(weights[:,[3,4,7,8,11,12]].sum(1)>.001)|(vertices[:,2]<-120)]=0
    i,j=np.vstack([edges,edges[:,::-1]]).T
    a=1/np.maximum(2,np.linalg.norm(vertices[i]-vertices[j],axis=1))**1.6
    a/=np.bincount(i,a)[i]
    blend=weights.copy()
    for step in range(5):
        near=np.zeros_like(weights)
        np.add.at(near,i,blend[j]*a[:,None])
        blend+=.55*mask[:,None]*(near-blend)
        blend+=.04*(weights-blend)
    blend[np.arange(len(blend))[:,None],np.argsort(-blend)[:,4:]]=0
    blend/=blend.sum(1)[:,None]
    # Narrow the transition between consecutive finger links only.
    # Leave the true joint centre, wrist/web and terminal pads untouched.
    joints=np.array(mesh["j"])
    for b in range(2,20):
        if b%4 not in (2,3):continue
        a=b-1
        along=joints[b]-joints[a]
        u=(vertices-joints[b])@(along/np.linalg.norm(along))
        use=(blend[:,a]+blend[:,b]>.9999999)&(blend[:,a]>.005)&(blend[:,b]>.005)&(mask==0)
        # Blend the gradient through the centre in rest space. The
        # dominant link stays dominant, and both influence weights sum to 1.
        mix=blend[use,a:b+1]
        exponent=1+.30*np.clip(np.abs(u[use])/6.,0,1)
        mix=mix**exponent[:,None]
        blend[use,a:b+1]=mix/mix.sum(1,keepdims=True)
    mesh['web']=ids.tolist()
    mesh['webTri']=sample.ravel().tolist()
    mesh['w']=[[int(i),int(j),round(blend[i,j],9)] for i,j in zip(*np.nonzero(blend))]
    return mesh
