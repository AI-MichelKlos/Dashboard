"""Fetch aggregate Jobindsats statistics for Hvor er jobbene?"""
import json, re
from fetch_senior_dashboard import get, normal, num, ROOT
import urllib.request
def fetch(t,params='',period='latest:1'):
    return get(f'data/{t}?mgroup.*=*&period.M={period}&{params}&format=json')
if __name__=='__main__':
    for t,params in [('y25i07','hierarchy._nykom=/&hierarchy._esco_uri=level:esco'),('y25i07','hierarchy._reko=*'),('y25i14','hierarchy._region=/'),('y25i13_esco','hierarchy._nykom=/&hierarchy._ygrpi13_esco=/1/&hierarchy._akassebl=/&hierarchy._esco_uri=level:esco')]:
        try:
            d=fetch(t,params)
            print(t,len(d['rows']),d['columns'],d['rows'][:2],d['rows'][-1:])
        except Exception as e: print(t,str(e)[:250])
    d=json.load(urllib.request.urlopen('https://api.statbank.dk/v1/tableinfo/RAS501?lang=da'))
    for v in d['variables']: print(v['id'],v['text'],v['values'][:2],v['values'][-1])
