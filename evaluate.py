"""Run in a separate directory. Anonymous synthetic data only."""
import csv
from pathlib import Path
from time import perf_counter
from core import DB, analyse, extract, validate_notice

def evaluate(folder):
    folder=Path(folder)
    folder.mkdir(exist_ok=True)
    db=DB(local_file=':memory:')
    db.seed()
    samples=[]
    predictions=[]
    offers=[]
    for ix,po in enumerate(['PO-104','PO-105','PO-106','PO-107','PO-108','PO-109']):
        order=db.rows('select * from ss_items join ss_orders using(sku) where po=?',po)[0]
        cases=[(2,60),(5,30),(6,60),(7,85),(9,40)]
        if po in ('PO-104','PO-109'):
            cases.extend((d,w) for d,w in [(5,10),(5,45),(5,90),(6,10),(6,50),(6,70),(6,95),(7,10),(7,40),(7,60),(7,95)])
        for delay,weight in cases:
            start=perf_counter()
            notice=f"{po}: {order['qty']} {order['unit']} delayed by {delay} days."
            ref,d,q,_=extract(notice,'','')
            d,q,problems=validate_notice(notice,order,{},d,q)
            assert not problems and (ref,d,q)==(po,delay,order['qty'])
            b=analyse(db,po,d,q,weight)
            eligible=[r for r in b['offers'] if 'score' in r]
            outcome=eligible[0]['vendor'] if eligible else b['state']
            ms=(perf_counter()-start)*1000
            sid=f"S{len(samples)+1:02d}"
            samples.append([sid,notice,b['gap'],b['cut'],order['material'],order['stock'],order['usage_day'],weight,'',''])
            predictions.append([sid,outcome,b['gap'],round(ms,3)])
            for o in sorted(b['offers'],key=lambda x:x['id']):
                offers.append([sid,o['vendor'],o['price'],o['freight'],o['capacity'],o['moq'],o['lead'],o['spec_ok'],o['valid_until']])
    for filename,headers,rows in [
        ('expert','id,notice,shortage,first_shortage_day,material,stock,daily_usage,cost_weight,expert_choice,notes',samples),
        ('offers','id,vendor,unit_price,freight,capacity,minimum,lead_days,spec_ok,valid_until_day',offers),
        ('predictions','id,choice,gap,local_ms',predictions)]:
        with (folder/(filename+'.csv')).open('x',newline='',encoding='utf-8-sig') as f:
            w=csv.writer(f);w.writerow(headers.split(','));w.writerows(rows)
    print(len(samples),'synthetic scenarios. Max local ms:',max(r[-1] for r in predictions))

if __name__=='__main__':
    import sys
    evaluate(sys.argv[1] if len(sys.argv)>1 else 'evaluation')
