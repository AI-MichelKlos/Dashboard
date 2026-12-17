"""Public aggregates for Hvor er jobbene. No credentials in published files."""
import csv, io, json, os, re, time, urllib.request, urllib.parse, urllib.error
from datetime import datetime
from zoneinfo import ZoneInfo
from fetch_senior_dashboard import get, normal, num, ROOT

OUT = ROOT / 'data/jobs'
OUT.mkdir(exist_ok=True)
NOW = datetime.now(ZoneInfo('Europe/Copenhagen')).isoformat(timespec='seconds')
def write(file, data):
    raw = json.dumps(data, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
    (OUT/file).write_text(raw, encoding='utf8')
    return len(raw)

def read(file):
    return json.loads((OUT/file).read_text(encoding='utf8')) if (OUT/file).exists() else {}

def metadata(t):
    spec = get(f'table/{t}?format=json')
    hs = {h['hierarchy_id']:h for d in spec['dimensions'] for h in d['hierarchies']}
    periods = sorted(v['period_id'] for p in spec['periods'] if p['periodtype_id']=='M' for v in p['values'])
    return hs, periods

def fetch(t,params,period='latest:1'):
    payload = get(f'data/{t}?mgroup.*=*&period.M={period}&{params}&format=json')
    cols, rows = payload['columns'], payload['rows']
    assert rows and 'Periode' in cols, (t,cols)
    print(t,period,len(rows),flush=True)
    return [dict(zip(cols,row)) for row in rows]

def col(row,*terms,exclude=()):
    for term in terms:
        for key in row:
            if normal(term) in normal(key) and not any(normal(x) in normal(key) for x in exclude):
                return key
    raise ValueError(f'{terms} mangler i {list(row)}')

def val(v):
    if str(v).strip() in ('...','-','.', '..', '','None','*'): return None
    n=num(v)
    return int(n) if n is not None and n.is_integer() else n

def name(s):
    return re.sub(r'^\([0-9.]+\)\s*|\s*\([0-9.]+\)$','',s).strip()

def key(s):
    k=normal(s.removesuffix(' Kommune'))
    return {'vesthimmerlands':'vesthimmerland','bronderslevdronninglund':'broenderslev','broenderslevdronninglund':'broenderslev','nordfyn':'nordfyns'}.get(k,k)

def employment():
    # A dropped Statbank connection should not interrupt the daily map refresh.
    for attempt in range(3):
        try:
            return fetch_employment()
        except (ConnectionError, TimeoutError, urllib.error.URLError) as exc:
            if attempt==2 or (isinstance(exc, urllib.error.HTTPError) and exc.code<500 and exc.code!=429):
                raise
            time.sleep(5*(attempt+1))

def fetch_employment():
    base='https://api.statbank.dk/v1/'
    meta=json.load(urllib.request.urlopen(base+'tableinfo/RAS501?lang=da',timeout=40))
    filters=[]
    for v in meta['variables']:
        values=v['values']
        if v.get('time') or v['id'].lower()=='tid':
            year=max(x['id'] for x in values)
            code=year
        elif 'arbejdssted' in v['text'].lower() or 'område' in v['text'].lower():
            code='*'
        else:
            code=next((x['id'] for x in values if 'i alt' in x['text'].lower()),'*')
        filters.append({'code':v['id'],'values':[code]})
    body={'table':'RAS501','format':'CSV','lang':'da','variables':filters}
    req=urllib.request.Request(base+'data',data=json.dumps(body).encode(),headers={'Content-Type':'application/json'})
    raw=urllib.request.urlopen(req,timeout=60).read()
    try: raw=raw.decode('utf-8-sig')
    except UnicodeDecodeError: raw=raw.decode('cp1252')
    rows=csv.reader(io.StringIO(raw),delimiter=';')
    header=next(rows)
    idx=next(i for i,v in enumerate(filters) if v['values']==['*'])
    d={}
    for r in rows:
        if not r: continue
        a=key(r[idx])
        d[a]=d.get(a,0)+int(r[-1])
    assert len(d)>=98 and 2500000 < d.get('helelandet',0) < 4000000,(header,list(d)[:5])
    return dict(year=year,values=d,sourceUpdated=meta['updated'],filters=filters,latestPeriod=year)

def survey():
    t='y25i14'
    _, periods=metadata(t)
    latest=periods[-1]
    rows=fetch(t,'hierarchy._region=/','latest:24')
    series={}
    for r in rows:
        total=val(r['Rekrutteringsforsøg'])
        empty=val(r['Antal ubesatte rekrutteringsforsøg'])
        other=val(r['Antal rekrutteringsforsøg besat med manglende kvalifikationer'])
        rate=val(r['Andel ubesatte rekrutteringsforsøg'])
        if None in (total,empty,other,rate): continue
        assert total>0 and 0<=empty+other<=total and abs(empty/total-rate)<0.006
        series[r['Periode']]=dict(total=total,open=empty,other=other,rate=round(rate*100,2))
    r=next(r for r in rows if r['Periode']==latest)
    skills={k.split(',',1)[1].strip():val(v) for k,v in r.items() if k.startswith('Manglende kvalifikationer,')}
    assert len(skills)==7 and all(x is not None for x in skills.values())
    roles=fetch(t,'hierarchy._region=/&hierarchy._escostar_rs=level:esco',latest)
    rc=col(roles[0],'stillingsbetegnelse')
    top=[]
    for row in roles:
        n=val(row['Antal ubesatte rekrutteringsforsøg'])
        share=val(row['Andel ubesatte rekrutteringsforsøg'])
        if n is not None: top.append(dict(name=name(row[rc]),value=n,rate=round(100*share,2) if share is not None else None))
    top.sort(key=lambda r:-r['value'])
    assert len(top)>=15 and max(series)==latest
    print('Rekruttering',latest,series[latest],top[:3])
    return dict(latestPeriod=latest,series=series,skills=skills,top=top)


# These are the occupations for which STAR samples at regional level (2026).
# Keep rows even when STAR withholds one or more cells. Never derive them by subtraction.
REGIONAL_ROLES = (
    'Fuldmægtig', 'Læge', 'Psykolog', 'Elektriker', 'Kok', 'Køkkenmedhjælper',
    'Produktionsmedarbejder', 'Bogholderi- og regnskabsassistent', 'Kontormedarbejder',
    'Afdelingsleder', 'Projektleder', 'Pædagog', 'Pædagogmedhjælper', 'Socialpædagog',
    'Socialrådgiver', 'Rengøringsassistent', 'Butiksassistent', 'Kundeservicemedarbejder',
    'Handicaphjælper', 'Social- og sundhedsassistent', 'Social- og sundhedshjælper',
    'Sygeplejerske', 'Lager- og logistikmedarbejder', 'Folkeskolelærer'
)
def regional():
    table='y25i14'
    _, periods=metadata(table)
    latest=periods[-1]
    regions=['Hele landet','Hovedstaden','Sjælland','Syddanmark','Midtjylland','Nordjylland']
    query='hierarchy._region=*&hierarchy._escostar_rs=level:esco'
    rows=fetch(table,query,latest)
    rc=col(rows[0],'stillingsbetegnelse')
    ac=col(rows[0],'område','region')
    cells={}
    for row in rows:
        region=row[ac].removeprefix('Region ').strip()
        if region not in regions: continue
        role=name(row[rc])
        raw=val(row['Andel ubesatte rekrutteringsforsøg'])
        if raw is None: continue
        assert row['Periode']==latest and 0<=raw<=1
        counts=cells.setdefault(role,[None]*len(regions))
        idx=regions.index(region)
        assert counts[idx] is None,(role,region)
        counts[idx]=round(raw*100,2)
    if not any(row[0] is not None for row in cells.values()):
        raise ValueError('Landstal mangler for regionale stillinger')
    available=[k for k,v in cells.items() if any(x is not None for x in v[1:])]
    print('regional available',len(available),sorted(available)[:35])
    # Some vintages use a longer title for generalists and the previous office title.
    picks=[]
    for title in REGIONAL_ROLES:
        options=[title]
        if title=='Fuldmægtig':
            options.extend(k for k in available if k.startswith('Fuldmægtig,'))
        if title=='Kontormedarbejder':
            options.append('Kontormedhjælper')
        picks.append(next((k for k in options if k in available),next((k for k in options if k in cells),title)))
    if len(available)==24 and set(available)!=set(picks):
        print('regional names from API',available)
        picks=sorted(available)
    data=[{'name':k,'rates':cells.get(k,[None]*6)} for k in picks]
    assert len(set(picks))==24
    coverage=[sum(r['rates'][i] is not None for r in data) for i in range(6)]
    print('regional coverage',coverage)
    assert coverage[0]>=20 and min(coverage[1:])>=5,coverage
    return dict(latestPeriod=latest,regions=regions,rows=data,measure='Andel ubesatte rekrutteringsforsøg',
                unit='pct.',dataset=table,filters=query,checkedAt=NOW)

def region_totals():
    """Fetch all occupations together. Never sum the published occupation rows."""
    table='y25i14'
    latest=metadata(table)[1][-1]
    query='hierarchy._region=*'
    rows=fetch(table,query,latest)
    area=col(rows[0],'område','region')
    columns={
        'ads':'Jobopslag',
        'hires':'Rekrutteringer',
        'openRate':'Andel ubesatte rekrutteringsforsøg',
        'open':'Antal ubesatte rekrutteringsforsøg',
        'otherRate':'Andel rekrutteringsforsøg besat med manglende kvalifikationer',
        'other':'Antal rekrutteringsforsøg besat med manglende kvalifikationer',
        'total':'Rekrutteringsforsøg'
    }
    regions=['Hele landet','Hovedstaden','Sjælland','Syddanmark','Midtjylland','Nordjylland','Uoplyst område']
    areas={}
    print('Regionstal',latest,list(rows[0]),[r[area] for r in rows])
    for row in rows:
        key=row[area].strip().removeprefix('Region ')
        if key.lower().startswith('uoplyst'): key='Uoplyst område'
        if key not in regions or key in areas or row['Periode']!=latest:
            raise ValueError(('Uventet område eller periode',key,row['Periode']))
        values={}
        for field,label in columns.items():
            n=val(row[label])
            if n is not None:
                if field.endswith('Rate'):
                    assert 0<=n<=1,(key,field,n)
                    n=round(n*100,2)
                else:
                    assert isinstance(n,int) and n>=0,(key,field,n)
            values[field]=n
        areas[key]=values
    for key in regions[:-1]:
        assert key in areas and areas[key]['total'] and all(n is not None for n in areas[key].values()),key
        v=areas[key]
        for field in ('open','other'):
            assert abs(v[field]/v['total']-v[field+'Rate']/100)<0.006,(key,field,v)
    return dict(latestPeriod=latest,dataset=table,filters=query,checkedAt=NOW,areas=areas)

def overview():
    _,p=metadata('y25i07')
    rows=fetch('y25i07','hierarchy._reko=*','latest:36')
    areas={}
    for row in rows:
        area=row['Område']
        if 'uoplyst' in area.lower(): continue
        areas.setdefault(area,{})[row['Periode']]=val(row['Antal nyopslåede stillinger'])
    assert len(areas)==104 and areas['Hele landet'][p[-1]]>0,len(areas)
    assert all(p[-1] in d and p[-13] in d for d in areas.values())
    return dict(latestPeriod=p[-1],periods=p[-36:],areas=areas)

def occupations():
    t='y25i07'
    hs,p=metadata(t)
    periods=p[-13:]
    jobnames=[v['value_name'] for l in hs['_esco_uri']['levels'] if l['level_id']=='esco' for v in l['values']]
    ids={n:i for i,n in enumerate(jobnames)}
    areas={}
    for hierarchy in ('_region','_nykom'):
        geo=[x for l in hs[hierarchy]['levels'] for x in l['values'] if 'uoplyst' not in x['value_name'].lower() and (hierarchy=='_region' or x['value_id']!='/')]
        for i in range(0,len(geo),7):
            chunk=geo[i:i+7]
            query=','.join(g['value_id'] for g in chunk)
            rows=fetch(t,f'hierarchy.{hierarchy}={query}&hierarchy._esco_uri=level:esco','latest:13')
            rc=col(rows[0],'stillingsbetegnelse')
            for g in chunk: areas[g['value_name']]=[{} for _ in periods]
            for r in rows:
                n=val(r['Antal nyopslåede stillinger'])
                if n is not None:
                    areas[r['Område']][periods.index(r['Periode'])][ids[r[rc]]]=n
            time.sleep(1)
    assert len(areas)==104 and len(areas['Hele landet'][-1])>100,len(areas)
    for i,month in enumerate(periods):
        assert len(areas['Hele landet'][i])>100
    return dict(latestPeriod=p[-1],periods=periods,names=jobnames,areas=areas)

def update_plan(old):
    """Run once daily, then check whether Jobindsats has published a new period."""
    # When the only missing source is RAS501, a retry need not download the
    # large Jobindsats extracts again. Manual refreshes still fetch all data.
    previous=old.get('sourceStatus',{})
    if (os.getenv('GITHUB_EVENT_NAME')=='push'
        and old.get('checkedAt','')[:10]==NOW[:10]
        and old.get('updateStatus',{}).get('failed')==['employment']
        and all(previous.get(k,{}).get('state')=='ok'
                for k in ('survey','regional','regionTotals','overview','occupations'))):
        return {'employment'}
    if (os.getenv('GITHUB_EVENT_NAME')!='schedule'
        or old.get('checkedAt','')[:10]!=NOW[:10]
        or old.get('updateStatus',{}).get('state')!='ok'):
        return None
    changed=set()
    for table, keys in [('y25i14',('survey','regional','regionTotals')),('y25i07',('overview','occupations'))]:
        try:
            latest=metadata(table)[1][-1]
        except Exception:
            # Let the normal refresh record any persistent source failure.
            changed.update(keys)
            continue
        if any(old.get('sourceStatus',{}).get(k,{}).get('latestPeriod')!=latest for k in keys):
            changed.update(keys)
        print('Periodekontrol',table,latest,flush=True)
    return changed

def main():
    old=read('status.json')
    plan=update_plan(old)
    if plan==set():
        print('Ingen nye perioder siden dagens opdatering.')
        return
    statuses={}
    for label,table,fn in [('survey','y25i14',survey),('regional','y25i14',regional),('regionTotals','y25i14',region_totals),('overview','y25i07',overview),('employment','RAS501',employment),('occupations','y25i07',occupations)]:
        if plan is not None and label not in plan:
            statuses[label]=old['sourceStatus'][label]
            continue
        previous=read(label+'.json')
        info=statuses[label]=dict(dataset=table,checkedAt=NOW,source='Danmarks Statistik' if table=='RAS501' else 'Jobindsats.dk')
        try:
            result=fn()
            assert result['latestPeriod']>=previous.get('latestPeriod','')
            if label=='employment' and statuses['overview']['state']=='ok':
                assert all(key(a) in result['values'] for a in read('overview.json')['areas'])
            size=write(label+'.json',result)
            print(label,result['latestPeriod'],size)
            info.update(state='ok',latestPeriod=result['latestPeriod'])
        except Exception as exc:
            print('::error::',label,repr(exc)[:450])
            info.update(state='stale' if previous else 'failed',latestPeriod=previous.get('latestPeriod'))
    for key1,key2 in [('survey','regional'),('survey','regionTotals'),('overview','occupations')]:
        a,b=statuses[key1],statuses[key2]
        if a.get('latestPeriod')!=b.get('latestPeriod') and a['state']==b['state']=='ok':
            print('::error::Forskellige perioder for',key1,key2)
            statuses[min((key1,key2),key=lambda k: statuses[k]['latestPeriod'])]['state']='stale'
    failed=[k for k,v in statuses.items() if v['state']!='ok']
    write('status.json',dict(checkedAt=NOW,sourceStatus=statuses,updateStatus=dict(state='partial' if failed else 'ok',failed=failed)))
if __name__=='__main__': main()
