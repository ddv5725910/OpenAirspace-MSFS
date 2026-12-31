"""Prepare one FAA snapshot at launch; never poll during flight.

This is a data/source preparation tool, not an in-game renderer. Compiler and
installation are separate stages; a fresh JSON file is not a refreshed BGL.
Only original public-data requests and code are used.
"""
from __future__ import annotations
import argparse, concurrent.futures, datetime as dt, hashlib, html, json, re, tempfile, os, uuid
from pathlib import Path
import requests
import build_airspace as b

WFS='https://tfr.faa.gov/geoserver/TFR/ows'
LIST='https://tfr.faa.gov/tfrapi/getTfrList'
DETAIL='https://tfr.faa.gov/tfrapi/getWebText'
TFR_PARAMS=dict(service='WFS',version='1.1.0',request='GetFeature',typeName='TFR:V_TFR_LOC',maxFeatures=1000,outputFormat='application/json',srsname='EPSG:4326')
UTC=dt.timezone.utc
DATE=r'([A-Za-z]+\s+\d{1,2},\s+\d{4}\s+at\s+\d{4}\s+UTC)'
DAILY=re.compile(r'In UTC:\s*(\d{4})\s+to\s+(\d{4})\s+UTC\s+Daily starting\s+([A-Za-z]+\s+\d{1,2})\s+and ending\s+([A-Za-z]+\s+\d{1,2})',re.I)
ALT=re.compile(r'Altitude:\s*From\s+(the surface|(?:and including\s+)?([\d.,]+)\s+feet\s+(MSL|AGL))\s+up to\s+(?:and including\s+)?([\d.,]+)\s+feet\s+(MSL|AGL)',re.I)

def clean(s):return re.sub(r'\s+',' ',html.unescape(re.sub(r'<[^>]*>',' ',str(s)))).strip()
def time_value(s):
    if s.strip().lower()=='permanent':return None
    m=re.search(DATE,s,re.I)
    if not m:
        day=re.search(r'([A-Za-z]+\s+\d{1,2},\s+\d{4})\s+UTC',s,re.I)
        if day:
            try:return dt.datetime.strptime(day[1],'%B %d, %Y').replace(tzinfo=UTC).timestamp()
            except ValueError:pass
        raise ValueError('unrecognized date')
    for fmt in ('%B %d, %Y at %H%M UTC','%b %d, %Y at %H%M UTC'):
        try:return dt.datetime.strptime(m.group(1),fmt).replace(tzinfo=UTC).timestamp()
        except ValueError:pass
    raise ValueError('invalid UTC timestamp')

def parse_detail(text):
    text=clean(text);blocks=re.split(r'Airspace Definition\s*:',text,flags=re.I)[1:]
    if not blocks:raise ValueError('no airspace definitions')
    issue=re.search(r'Issue Date\s*:\s*(.*?)\s+Location\s*:',text,re.I)
    start=re.search(r'Beginning Date and Time\s*:\s*(.*?)\s+Ending Date and Time\s*:',text,re.I)
    end=re.search(r'Ending Date and Time\s*:\s*(.*?)\s+Reason for NOTAM\s*:',text,re.I)
    if not (issue and start and end):raise ValueError('missing validity')
    st=time_value(issue.group(1)) if start.group(1).lower()=='effective immediately' else time_value(start.group(1));en=time_value(end.group(1))
    if st is None or (en is not None and en<=st):raise ValueError('invalid validity')
    result=[]
    for block in blocks:
        match=ALT.search(block)
        if not match:raise ValueError('unresolved vertical limits (including unlimited)')
        lo=0 if match[1].lower()=='the surface' else float(match[2].replace(',',''));lc='SFC' if match[1].lower()=='the surface' else match[3].upper();hi=float(match[4].replace(',',''));hc=match[5].upper()
        # Per-part effective periods must be recognized; do not assume global dates for recurring windows.
        eff=re.search(r'Effective Date\(s\):\s*From\s+'+DATE+r'(?:\s*\([^)]*\))?\s+To\s+(Permanent|'+DATE+r')',block,re.I)
        intervals=[]
        if eff:
            part_st=time_value(eff[1]);part_en=time_value(eff[2])
            if part_en is not None and part_en<=part_st:raise ValueError('invalid part interval')
            tail=block[eff.end():].split('ENDSECTION',1)[0]
            if re.search(r'\b(?:daily|weekly|each day|From\s+[A-Za-z]+\s+\d{1,2},)\b',tail,re.I):raise ValueError('complex/repeating periods not supported')
            intervals=[(part_st,part_en)]
        else:
            daily=DAILY.search(block)
            if daily:
                year=dt.datetime.fromtimestamp(st,UTC).year
                first=dt.datetime.strptime(daily[3]+' '+str(year),'%B %d %Y').replace(tzinfo=UTC)
                last=dt.datetime.strptime(daily[4]+' '+str(year),'%B %d %Y').replace(tzinfo=UTC)
                if last<first:last=last.replace(year=year+1)
                if (last-first).days>366:raise ValueError('daily interval too long')
                def clock(day,hhmm):
                    if hhmm=='2400':return day+dt.timedelta(days=1)
                    return day.replace(hour=int(hhmm[:2]),minute=int(hhmm[2:]))
                for i in range((last-first).days+1):
                    day=first+dt.timedelta(days=i);a=clock(day,daily[1]);z=clock(day,daily[2]);z=z+dt.timedelta(days=1) if z<=a else z
                    intervals.append((a.timestamp(),z.timestamp()))
            elif en is None and not re.search(r'Effective Date|Daily|Weekly|each day',block,re.I):
                # A permanent notice with no separate part schedule inherits the explicit issue time.
                intervals=[(st,None)]
            else:raise ValueError('unresolved effective period')
        result.append(dict(LOWER_VAL=lo,LOWER_CODE=lc,LOWER_UOM='FT',UPPER_VAL=hi,UPPER_CODE=hc,UPPER_UOM='FT',intervals=intervals))
    return result

def bounded_json(url,params=None):
    with requests.get(url,params=params,timeout=(8,20),stream=True,headers={'User-Agent':'OpenAirspace-MSFS/0.1'}) as r:
        r.raise_for_status();data=bytearray()
        for chunk in r.iter_content(65536):
            data+=chunk
            if len(data)>8_000_000:raise ValueError('response too large')
        return json.loads(data)

def atomic_json(path,obj):
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=path.parent,delete=False) as f:
        json.dump(obj,f,sort_keys=True,separators=(',',':'),ensure_ascii=False);f.write('\n');temp=Path(f.name)
    os.replace(temp,path)

def digest(features):
    # Sort by identity, preserving coordinate ordering. Ignore changing retrieval timestamps.
    rows=sorted(features,key=lambda f:str(f['properties']['OBJECTID']));return hashlib.sha256(json.dumps(rows,sort_keys=True,separators=(',',':')).encode()).hexdigest()

def fetch_tfr(cache,now=None,get=bounded_json):
    now=dt.datetime.now(UTC).timestamp() if now is None else now
    wfs=get(WFS,TFR_PARAMS); listing=get(LIST); features=wfs.get('features');
    if not isinstance(features,list) or not isinstance(listing,list) or len(features)>=1000 or wfs.get('numberMatched',len(features))!=len(features):raise ValueError('incomplete FAA TFR response')
    groups={}
    for f in features:
        p=f['properties'];m=re.fullmatch(r'(\d+/\d+)-(\d+)-.*',str(p.get('NOTAM_KEY','')))
        if not m:raise ValueError('unknown FAA geometry identity')
        groups.setdefault(m[1],[]).append((int(m[2]),f))
    listed={str(x.get('notam_id') or x.get('gid')):x for x in listing}; details=cache.get('details',{}); new_details={}; active=[]; skipped=[]
    def load(group):
        id,rows=group;mtime=str(listed.get(id,{}).get('mod_abs_time',''))+'|'+str(max(str(f['properties'].get('LAST_MODIFICATION_DATETIME','')) for _,f in rows))
        old=details.get(id,{})
        if old.get('revision')==mtime and old.get('parts') and all('intervals' in part for part in old['parts']):return id,old
        payload=get(DETAIL,{'notamId':id});text=payload[0]['text'] if isinstance(payload,list) else payload['text'];parts=parse_detail(text);return id,{'revision':mtime,'parts':parts}
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        pending={pool.submit(load,g):g[0] for g in groups.items()}
        for future in concurrent.futures.as_completed(pending):
            id=pending[future]
            try:i,data=future.result();new_details[i]=data
            except Exception as e:skipped.append({'notam':id,'reason':str(e)[:200]})
    for id,rows in groups.items():
        if id not in new_details:continue
        if id not in listed:skipped.append({'notam':id,'reason':'geometry not in current FAA list'});continue
        parts=new_details[id]['parts'];same=all(x==parts[0] for x in parts)
        if not same and (len(parts)!=len(rows) or sorted(i for i,_ in rows)!=list(range(1,len(parts)+1))):
            skipped.append({'notam':id,'reason':'could not match geometry to vertical/time parts'});continue
        for idx,feature in rows:
            part=parts[0] if same else parts[idx-1]
            valid=next(((st,en) for st,en in part['intervals'] if now>=st and (en is None or now<en)),None)
            if valid is None:continue
            geom=feature.get('geometry');fp=feature['properties'];gid=fp.get('GID')
            if gid is None or not geom or geom.get('type') not in ('Polygon','MultiPolygon'):
                skipped.append({'notam':id,'reason':'invalid polygon'});continue
            p={**{k:v for k,v in part.items() if k!='intervals'},'start':valid[0],'end':valid[1],'OBJECTID':int(gid),'GLOBAL_ID':'TFR|'+id+'|'+str(gid),'NAME':'TFR '+id,'NOTAM':id}
            active.append({'type':'Feature','properties':p,'geometry':geom})
    for id in sorted(set(listed)-set(groups)):skipped.append({'notam':id,'reason':'no polygon in published FAA geometry feed'})
    if len({f['properties']['OBJECTID'] for f in active})!=len(active):raise ValueError('duplicate active TFR IDs')
    return {'type':'FeatureCollection','features':active,'source':WFS,'retrieved_utc':dt.datetime.fromtimestamp(now,UTC).isoformat(),'details':new_details,'source_geometry_count':len(features),'listed_notams':len(listed),'skipped':sorted(skipped,key=lambda x:x['notam']),'digest':digest(active)}

def layer_revision(cat):
    meta=b.get_json(b.HOST+b.SOURCE[cat]+'/FeatureServer/0',{'f':'json'})
    edits=meta.get('editingInfo') or {}
    if not isinstance(edits.get('dataLastEditDate'),int) or not meta.get('serviceItemId'):return None
    return [meta['serviceItemId'],edits['dataLastEditDate'],edits.get('schemaLastEditDate')]

def fetch_fixed(cat,previous,region=None):
    rev=layer_revision(cat)
    if rev is not None and previous.get('revision')==rev and previous.get('bbox')==region and previous.get('digest'):
        return previous
    fresh=b.fetch(cat,region)
    after=layer_revision(cat)
    if rev is not None and after!=rev:raise ValueError('FAA layer changed during download; retry next startup')
    fresh['revision']=after if rev is not None else None
    fresh['digest']=digest(fresh['features'])
    return fresh

def startup(folder,classes=('B','C','D'),build=False,region=None,satisfied=None):
    folder=Path(folder);satisfied=satisfied or {};folder=folder/('bbox-'+hashlib.sha256(repr(region).encode()).hexdigest()[:12]) if region else folder;state_path=folder/'startup-state.json';old=json.loads(state_path.read_text(encoding='utf-8')) if state_path.exists() else {}; at=dt.datetime.now(UTC).isoformat();state={'checked_at':at,'layers':{},'prepared':old.get('prepared',{}),'compiled':False}; changed=[]
    for cat in classes:
        path=folder/(cat+'.json');previous=json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}; oldhash=previous.get('digest')
        try:
            if cat=='TFR': fresh=fetch_tfr(previous)
            else:fresh=fetch_fixed(cat,previous,region)
            # Preserve the last verified data file if there is a network or parse failure.
            if fresh is not previous:atomic_json(path,fresh)
            modified=fresh['digest']!=oldhash
            state['layers'][cat]={'status':'partial' if fresh.get('skipped') else 'fresh','changed':modified,'features':len(fresh['features']),'path':path.name,'digest':fresh['digest'],'skipped':len(fresh.get('skipped',[]))}
            if build and satisfied.get(cat)!=fresh['digest'] and (state['prepared'].get(cat,{}).get('digest')!=fresh['digest'] or not (folder/state['prepared'].get(cat,{}).get('source','absent')/'report.json').exists()):changed.append((cat,fresh))
        except Exception as e:
            state['layers'][cat]={'status':'stale' if previous else 'unavailable','changed':False,'features':len(previous.get('features',[])),'path':path.name if previous else None,'error':str(e)[:250],'use_as_current':False}
    for c,f in changed:
        out=folder/('source-'+c.lower()+'-'+dt.datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:8])
        try:
            b.generate(out,[c],[f],b.Terrain(Path(__file__).resolve().parent/'cache'/'terrain'))
            state['prepared'][c]={'digest':f['digest'],'source':out.name}
        except Exception as e:
            state['layers'][c]['prepare_error']=str(e)[:250]
    atomic_json(state_path,state);return state

if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--cache',type=Path,default=Path('startup-cache'));ap.add_argument('--classes',nargs='+',choices=(*b.SOURCE,'TFR'),default=['B','C','D','TFR']);ap.add_argument('--build-source',action='store_true',help='generate changed scenery sources, but do not compile or install them');ap.add_argument('--bbox',type=float,nargs=4);a=ap.parse_args();print(json.dumps(startup(a.cache,a.classes,a.build_source,a.bbox),ensure_ascii=True,indent=2))
