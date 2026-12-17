"""Sequential, reproducible local Realtime1 benchmark; no live pipeline changes."""
import argparse, csv, hashlib, http.client, json, math, os, random, statistics, time, wave
from datetime import datetime, timezone
from pathlib import Path
import numpy as np
from realtime1_provider import MODEL, request_body, parse_response, parse_bilingual
from realtime1_glossary import select_hints

MODES = ('direct','bilingual','preview')

def digest(b): return hashlib.sha256(b).hexdigest()
def load_audio(path):
    with wave.open(str(path),'rb') as w:
        if (w.getnchannels(),w.getsampwidth(),w.getframerate(),w.getcomptype()) != (1,2,16000,'NONE'):
            raise ValueError(f'{path.name}: requires PCM16 mono 16000 Hz WAV')
        n=w.getnframes()
        if not 0<n<=960000: raise ValueError(f'{path.name}: expected 0–60 seconds')
        raw=w.readframes(n)
        if len(raw)!=n*2: raise ValueError(f'{path.name}: truncated WAV')
    return np.frombuffer(raw,dtype='<i2').astype(np.float32)/32768, digest(raw)

def request_http(method,path,body=None,timeout=30):
    c=http.client.HTTPConnection('127.0.0.1',18010,timeout=timeout)
    h={'Accept':'application/json'}
    key=os.environ.get('LT_REALTIME1_API_KEY','')
    if key: h['Authorization']='Bearer '+key
    if body is not None: h['Content-Type']='application/json'
    try:
        c.request(method,path,body=body,headers=h)
        with c.getresponse() as r:
            raw=r.read(2*1024*1024+1)
            if r.status!=200: raise RuntimeError(f'HTTP {r.status}')
            if len(raw)>2*1024*1024: raise RuntimeError('response too large')
        return raw
    finally: c.close()

def finite(v): return v if isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v) and v>=0 else None

def timings(obj):
    t=obj.get('timings') or {}; t=t if isinstance(t,dict) else {}
    out={k:finite(t.get(k)) for k in ('prompt_ms','predicted_ms','prompt_n','predicted_n','prompt_per_second','predicted_per_second','draft_n','draft_n_accepted')}
    d,a=out['draft_n'],out['draft_n_accepted']
    out['draft_accept_pct']=100*a/d if d and a is not None and a<=d else None
    return out

def run_one(job,timeout,save_text):
    name,mode,gloss,repeat,body,sha,seconds=job
    row=dict(file=name,mode=mode,glossary=gloss,repeat=repeat,audio_sha256=sha,audio_seconds=seconds,request_sha256=digest(body),ok=False)
    start=time.perf_counter()
    try:
        raw=request_http('POST','/v1/chat/completions',body,timeout)
        row['http_ms']=(time.perf_counter()-start)*1000
        obj=json.loads(raw); row.update(timings(obj)); row['finish_reason']=obj['choices'][0].get('finish_reason')
        text,pt,ct=parse_response(raw); row.update(prompt_tokens=pt,completion_tokens=ct,output_sha256=digest(text.encode()))
        if mode=='bilingual': ja,zh=parse_bilingual(text); nonempty=bool(ja and zh)
        else: nonempty=bool(text.strip())
        row.update(ok=True,nonempty=nonempty)
        if save_text: row['output']=text
    except Exception as e:
        row.setdefault('http_ms',(time.perf_counter()-start)*1000);row['error']=type(e).__name__+(': '+str(e) if isinstance(e,RuntimeError) else '')
    return row

def stats(v):
    a=sorted(v);n=len(a)
    return dict(n=n,p50=a[math.ceil(n*.5)-1],p95=a[math.ceil(n*.95)-1],mean=statistics.mean(a),max=a[-1]) if n else None

def summarize(rows):
    out=[]
    for mode,gloss in sorted({(r['mode'],r['glossary']) for r in rows}):
        group=[r for r in rows if (r['mode'],r['glossary'])==(mode,gloss)];good=[r for r in group if r['ok']]
        s=dict(mode=mode,glossary=gloss,attempts=len(group),success=len(good),empty=sum(not r['nonempty'] for r in good))
        for k in ('http_ms','prompt_ms','predicted_ms','prompt_tokens','completion_tokens','predicted_per_second','draft_accept_pct'):
            s[k]=stats([r[k] for r in good if r.get(k) is not None])
        out.append(s)
    return out

def write_json(path,obj): path.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def main():
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='cmd',required=True)
    r=sub.add_parser('run');r.add_argument('audio',type=Path);r.add_argument('--label',required=True,choices=['off','mtp2','mtp3']);r.add_argument('--out',type=Path,required=True);r.add_argument('--repeats',type=int,default=3);r.add_argument('--warmup',type=int,default=1);r.add_argument('--glossary',choices=['off','on','both'],default='off');r.add_argument('--channel',default='');r.add_argument('--save-text',action='store_true');r.add_argument('--timeout',type=float,default=30)
    c=sub.add_parser('compare');c.add_argument('reports',nargs='+',type=Path)
    a=p.parse_args()
    if a.cmd=='compare':
        reports=[json.loads(x.read_text(encoding='utf-8')) for x in a.reports];base=reports[0]
        if not all(x.get('complete') for x in reports): raise SystemExit('Incomplete report: comparison refused')
        for x in reports[1:]:
            if x['workload_sha256']!=base['workload_sha256'] or x['warmup']!=base['warmup'] or x['timeout']!=base['timeout']: raise SystemExit('Workloads differ: comparison refused')
        for x in reports:
            for s in x['summary']:
                t=s['http_ms'];print(x['label'],s['mode'],s['glossary'],f"{s['success']}/{s['attempts']}", 'P50/P95 '+f"{t['p50']:.1f}/{t['p95']:.1f} ms" if t else 'no valid samples')
        print('Labels are operator supplied; verify server MTP settings separately.');return
    if not 1<=a.repeats<=100 or not 0<=a.warmup<=10 or not 0<a.timeout<=120: p.error('invalid repeat/warmup/timeout')
    if a.out.exists(): p.error('output directory must not exist (avoid overwriting reports)')
    files=sorted(a.audio.glob('*.wav')) if a.audio.is_dir() else [a.audio]
    if not files: p.error('no WAV files')
    models=json.loads(request_http('GET','/v1/models'))
    if MODEL not in [x.get('id') for x in models.get('data',[])]: raise SystemExit('Expected Realtime1 model alias not found at 18010')
    hints={m:'' for m in MODES}
    if a.glossary!='off':
        import yaml
        from glossary_router import GlossaryRouter
        root=Path(__file__).resolve().parent
        cfg=yaml.safe_load((root/'config.yaml').read_text(encoding='utf-8-sig'))
        router=GlossaryRouter(cfg.get('glossary'),root);router.select(a.channel);g=router.snapshot().glossary
        for m in MODES: hints[m],_=select_hints(g,'',preview=m=='preview')
        if not any(hints.values()): raise SystemExit('No enabled glossary hints; check config/channel')
    jobs=[]
    for f in files:
        audio,sha=load_audio(f)
        for m in MODES:
            for g in (['off','on'] if a.glossary=='both' else [a.glossary]):
                clip=audio[-128000:] if m=='preview' else audio
                body=json.dumps(request_body(clip,bilingual=m=='bilingual',preview=m=='preview',hints=hints[m] if g=='on' else ''),ensure_ascii=False,separators=(',',':')).encode()
                for i in range(a.repeats):jobs.append((f.name,m,g,i+1,body,sha,len(clip)/16000))
    random.Random(184).shuffle(jobs)
    fingerprint=digest(json.dumps([(j[0],j[1],j[2],j[3],digest(j[4]),j[5]) for j in jobs]).encode())
    a.out.mkdir(parents=True);rows=[]
    for m in MODES:
        sample=next(j for j in jobs if j[1]==m)
        for _ in range(a.warmup):run_one(sample,a.timeout,False)
    for i,j in enumerate(jobs,1):
        row=run_one(j,a.timeout,a.save_text);rows.append(row);print(f"{i}/{len(jobs)} {j[0]} {j[1]} {j[2]} {row['http_ms']:.1f}ms {'OK' if row['ok'] else row['error']}",flush=True)
        write_json(a.out/'report.json',dict(version='1.8.4',label=a.label,model=MODEL,created=datetime.now(timezone.utc).isoformat(),workload_sha256=fingerprint,warmup=a.warmup,timeout=a.timeout,rows=rows,summary=summarize(rows),complete=i==len(jobs)))
    fields=list(dict.fromkeys(k for row in rows for k in row if k!='output'))
    with (a.out/'samples.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore');w.writeheader();w.writerows([{k: ("'"+v if isinstance(v,str) and v.startswith(('=','+','-','@','\t','\r')) else v) for k,v in row.items()} for row in rows])
    print('Reports:',a.out)
if __name__=='__main__':main()
