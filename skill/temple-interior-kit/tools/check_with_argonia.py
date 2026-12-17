"""Check the compiled cells with skyrim-argonia's own room tools (run from a checkout of that project).

    cd <skyrim-argonia> && PYTHONPATH=. python3 <this file> <repo root of this kit> [cells to check on full meshes]

Lays every row of project/interiors/argonia/<cell>.draft_add.json with that project's
`tools.places.kit.world_tris` (its rotation rule: rot_z in radians, clockwise from above) and runs
its sealed-room test `kit.leaks` from eye height over every floor cell that has a ceiling. A cell
is sealed when nothing leaks. LOD meshes are used unless a cell is named (full meshes are slow).
"""
import sys, json, glob, os, time, numpy as np
R=os.path.abspath(sys.argv[1])
sys.path.append(R+'/skill/temple-interior-kit/tools')
from make_nif import read_glb
from tools.places import kit
K=R+'/skill/temple-interior-kit/assets/kit'
def geom(p, lod):
    f=K+('/lod/%s_LOD.glb'%p if lod else '/%s.glb'%p)
    vs,ts,o=[],[],0
    for _,pos,_,_,tri in read_glb(f):
        vs.append(pos); ts.append(tri+o); o+=len(pos)
    return np.concatenate(vs), np.concatenate(ts)
full=set(sys.argv[2].split(',')) if len(sys.argv)>2 else set()
cache={}
res={}
for f in sorted(glob.glob(R+'/project/interiors/argonia/*.draft_add.json')):
    d=json.load(open(f)); cid=os.path.basename(f).split('.')[0]; lod=cid not in full
    t0=time.time(); got=[]
    for r in d['rows']:
        k=(r['base'].split('__')[0],lod)        # paint variants share the mesh
        if k not in cache: cache[k]=geom(*k)
        got.append(kit.world_tris(*cache[k], r['pos'], r['rot_z']))
    tris=np.concatenate(got)
    slabs={(r['pos'][0],r['pos'][1],r['pos'][2]) for r in d['rows'] if r['base']=='MKI_Slab'}
    pts=[np.array([x,y,z+96.0]) for (x,y,z) in sorted(slabs) if (x,y,z+304) in slabs]
    pts=[p for p in pts if kit.in_room(p,tris)]
    lk=kit.leaks(tris, np.array(pts)) if pts else []
    res[cid]={'mesh':'lod' if lod else 'full','tris':len(tris),'points':len(pts),'leaks':len(lk),'first':lk[:2]}
    print(cid, res[cid]['mesh'], len(tris),'tris', len(pts),'standing points', len(lk),'leaking', '%.0fs'%(time.time()-t0), flush=True)
    for l in lk[:3]: print('   at',l['at'],'dirs',l['dirs'][:3])
json.dump(res,open(R+'/project/interiors/argonia/sealed_check.json','w'),indent=1)
