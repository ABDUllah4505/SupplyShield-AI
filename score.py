"""Score a completed independent review. Never infer missing labels."""
import csv,sys
from pathlib import Path
def read(path):
    with open(path,encoding='utf-8-sig') as f:return list(csv.DictReader(f))
root=Path('evaluation')
truth=read(sys.argv[1] if len(sys.argv)>1 else root/'expert.csv')
answer=read(root/'predictions.csv')
ids={r['id'] for r in answer if r['choice'] not in ('Monitor','Escalated')}
labels={r['id']:r['expert_choice'].strip().casefold() for r in truth if r['expert_choice'].strip()}
if len(truth)!=len({r['id'] for r in truth}):raise SystemExit('Duplicate scenario IDs')
if not ids<=labels.keys() or len(ids)<30:
    raise SystemExit(f'Not scored. {len(ids & labels.keys())}/{len(ids)} independent supplier labels entered.')
matches=sum(labels[r['id']]==r['choice'].casefold() for r in answer if r['id'] in ids)
print(f'Supplier agreement {matches}/{len(ids)} = {matches/len(ids):.1%}')
