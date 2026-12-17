"""Fetch aggregate Jobindsats statistics for Hvor er jobbene?"""
import json, re
from fetch_senior_dashboard import get, normal, num, ROOT
def discover():
    catalog=get('tables?format=json')
    def tables(x):
        if isinstance(x,list):
            for e in x: yield from tables(e)
        if isinstance(x,dict):
            row=normal(' '.join(str(v) for v in x.values() if isinstance(v,str)))
            if 'jobmaal' in row or 'arbejdskraftreserve' in row:
                yield from [v for v in x.values() if isinstance(v,str) and re.fullmatch(r'[a-zA-Z0-9_]+',v)]
            for e in x.values(): yield from tables(e)
    return list(dict.fromkeys(tables(catalog)))

def inspect(t):
    spec=get(f'table/{t}?format=json')
    hs={h['hierarchy_id']:h for d in spec['dimensions'] for h in d['hierarchies']}
    for k,h in hs.items():
        print(k,[(level.get('level_id'),len(level['values']),level['values'][:1]) for level in h['levels']])
    print(t,sorted(v['period_id'] for p in spec['periods'] if p['periodtype_id']=='M' for v in p['values'])[-3:])
    sample=get(f'data/{t}?mgroup.*=*&period.M=latest:1&format=json')
    print(sample['columns'],sample['rows'][:1])
if __name__=='__main__':
    ids=discover()
    print('Målinger for jobmål',ids)
    for t in ['y25i07','y25i14',*ids]:
        try: inspect(t)
        except Exception as exc: print(t,str(exc)[:180])
