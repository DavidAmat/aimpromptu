"""Task 4.1: add up the rows of the error map on val (rows-part-0?.jsonl of the reader agents) by step and kind. Run in the error-map folder:
cd /mnt/ssd2/aimpromptu/ocr/runs/phase4/error-map-val && python3 <repo>/aitu-backend/ocr/lab/experiments/e41_error_map/aggregate.py"""
import json,glob,collections
rows=[];bad=0
for f in sorted(glob.glob('rows-part-0?.jsonl')):
    for l in open(f):
        l=l.strip()
        if not l: continue
        try: r=json.loads(l); r['_part']=f[10:12]; rows.append(r)
        except Exception: bad+=1
crops_in=set(json.loads(l)['crop'] for f in glob.glob('crops-part-0?.jsonl') for l in open(f))
crops_rows=set(r['crop'] for r in rows)
notes=set(json.loads(l)['crop'] for f in glob.glob('notes-part-0?.jsonl') for l in open(f) if l.strip())
print('rows',len(rows),'unparsable',bad,'crops listed',len(crops_in),'crops with rows',len(crops_rows),'with notes',len(notes))
print('listed without rows or notes:',sorted(crops_in-crops_rows-notes))
print('listed without rows:',len(crops_in-crops_rows))
st=collections.Counter();stc=collections.defaultdict(set);kd=collections.Counter();kc=collections.defaultdict(set)
for r in rows:
    n=r.get('n_items') or 0
    st[r['step']]+=n; stc[r['step']].add(r['crop']); kd[(r['step'],r['kind'])]+=n; kc[(r['step'],r['kind'])].add(r['crop'])
tot=sum(st.values())
print('total n_items',tot)
for s,n in st.most_common(): print(f'{s:12s} {n:5d} items {len(stc[s]):3d} crops')
print('--- kinds')
for k,n in kd.most_common(30): print(f'{k[0]:12s} {k[1]:18s} {n:5d} {len(kc[k]):3d}')
print('notas-counting items',sum(r.get('n_items') or 0 for r in rows if r.get('counts_for')=='notas'))
print('sure false rows',sum(1 for r in rows if r.get('sure') is False))
