"""Extract per-workflow constraints from the finished packs (read-only) -> workflows.json."""
import json,glob,os,sys
P=sys.argv[1]+'/services/runtime/workforce_seed/packs'
L={}
for f in glob.glob(P+'/library-*.json'):
    for s in json.load(open(f)).get('skills',[]): L[(s['skill_id'],s['version'])]=s
LV={'L0':0,'L1':1,'L2':2,'L3':3,'L4':4,'L5':5}
out=[]
for f in sorted(glob.glob(P+'/*.json')):
    n=os.path.basename(f)[:-5]
    if not (n.startswith('ams-') or n.startswith('hr-h')): continue
    d=json.load(open(f))
    for w in d['workflows']:
        servers=set(); lvl=0; appr=0; human=0; writes=[]
        for st in w['definition']['steps']:
            if st.get('type')=='approval': appr+=1
            if st.get('type') in ('human','human_task'): human+=1
            ref=st.get('skill_ref') or {}
            s=L.get((ref.get('skill_id'),ref.get('version')))
            if not s: continue
            if s.get('mcp_server'): servers.add(s['mcp_server'])
            l=LV.get(s.get('delegation_level','L0'),0); lvl=max(lvl,l)
            if l>=2: writes.append(f"{s['mcp_server']}.{ref['skill_id']}")
        trig=[t.get('kind') for t in w.get('triggers',[])]
        out.append(dict(pack=n,worker=d['worker'].get('name') or d['worker'].get('display_name'),wf=w['id'].split('.')[0],
            title=w.get('title') or w.get('name'),status=w.get('status'),steps=len(w['definition']['steps']),
            servers=sorted(servers),max_level=f"L{lvl}",approvals=appr,writes=writes,triggers=trig,
            data_classes=w.get('data_classes',[]),tenants=(d.get('deployment') or {}).get('tenants') or [d.get('tenant_id')]))
json.dump(out,open(sys.argv[2],'w'),ensure_ascii=False,indent=1); print(len(out))
