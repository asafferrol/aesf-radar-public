"""Private watchlists and a source-provenance ledger, no remote calls."""
import hashlib
import json
import re
import time
import unicodedata
import datetime as dt

SCHEMA="""
CREATE TABLE IF NOT EXISTS watches(
 id TEXT PRIMARY KEY, label TEXT NOT NULL, terms TEXT NOT NULL, mode TEXT NOT NULL, created REAL NOT NULL, active INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS watch_hits(
 watch_id TEXT NOT NULL, source_id TEXT NOT NULL, target_key TEXT NOT NULL, source TEXT NOT NULL,
 url TEXT NOT NULL, title TEXT NOT NULL, language TEXT NOT NULL, publication TEXT, provider_time TEXT,
 first_seen REAL NOT NULL, last_seen REAL NOT NULL, method TEXT NOT NULL, evidence_hash TEXT NOT NULL,
 archive INTEGER NOT NULL, PRIMARY KEY(watch_id,source_id,target_key));
CREATE INDEX IF NOT EXISTS watch_hit_time ON watch_hits(watch_id,first_seen);
CREATE TABLE IF NOT EXISTS watch_minute_counts(
 watch_id TEXT NOT NULL,source_id TEXT NOT NULL,minute INTEGER NOT NULL,total INTEGER NOT NULL,
 PRIMARY KEY(watch_id,source_id,minute));
CREATE TABLE IF NOT EXISTS watch_lineage(
 watch_id TEXT NOT NULL, source_id TEXT NOT NULL, target_key TEXT NOT NULL, actor TEXT, action TEXT NOT NULL,
 subject TEXT, date_kind TEXT NOT NULL, PRIMARY KEY(watch_id,source_id,target_key));
CREATE TABLE IF NOT EXISTS source_runs(
 id INTEGER PRIMARY KEY AUTOINCREMENT, source_id TEXT NOT NULL, queued REAL NOT NULL,
 started REAL, ended REAL, state TEXT NOT NULL, count INTEGER, detail TEXT);
CREATE INDEX IF NOT EXISTS source_run_time ON source_runs(source_id,queued);
CREATE TABLE IF NOT EXISTS stream_events(
 id INTEGER PRIMARY KEY AUTOINCREMENT, source_id TEXT NOT NULL, detected REAL NOT NULL, state TEXT NOT NULL,
 detail TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS stream_event_time ON stream_events(detected);
"""
MAX_WATCHES=25
def norm(x):
    return "".join(c for c in unicodedata.normalize("NFKD",str(x).casefold()) if not unicodedata.combining(c))
def stamp(t):
    return dt.datetime.fromtimestamp(t,dt.timezone.utc).isoformat(timespec="microseconds")
def parse_ts(t):
    try:
        d=dt.datetime.fromisoformat(t.replace("Z","+00:00"))
        if d.tzinfo is None:return None
        return d.timestamp()
    except (ValueError,TypeError,AttributeError,OverflowError):return None
def make_watch(label,mode,terms):
    if mode not in ("all","any","phrase"):raise ValueError("Modo inválido")
    if not isinstance(terms,list) or any(not isinstance(x,str) or not x.strip() or len(x.strip())>120 for x in terms):raise ValueError("Términos inválidos")
    if not 1<=len(terms)<=8 or (mode=="phrase" and len(terms)!=1):raise ValueError("Entre uno y ocho términos; una frase en modo exacto")
    terms=list(dict.fromkeys(x.strip() for x in terms))
    label=str(label).strip()[:100] or " · ".join(terms)[:100]
    key=hashlib.sha256(json.dumps([mode,[norm(t) for t in terms]],ensure_ascii=False).encode()).hexdigest()[:20]
    return {"id":key,"label":label,"mode":mode,"terms":terms}
def add_watch(c,label,mode,terms,now=None):
    w=make_watch(label,mode,terms);now=time.time() if now is None else now
    existing=c.execute("SELECT active FROM watches WHERE id=?",(w["id"],)).fetchone()
    if (not existing or not existing[0]) and c.execute("SELECT count(*) FROM watches WHERE active=1").fetchone()[0]>=MAX_WATCHES:
        raise ValueError("Máximo de 25 seguimientos activos")
    c.execute("INSERT INTO watches VALUES(?,?,?,?,?,1) ON CONFLICT(id) DO UPDATE SET active=1,label=excluded.label",(w["id"],w["label"],json.dumps(w["terms"],ensure_ascii=False),w["mode"],now))
    return w
def watches(c,active=True):
    return [{"id":r[0],"label":r[1],"terms":json.loads(r[2]),"mode":r[3],"created_at":stamp(r[4]),"active":bool(r[5])} for r in c.execute("SELECT id,label,terms,mode,created,active FROM watches"+(" WHERE active=1" if active else "")+" ORDER BY created")]
def match(w,text):
    text=norm(text)
    found=[]
    for term in w["terms"]:
        t=norm(term)
        # Exact token/hashtag boundaries, avoiding Ferrol inside Ferrolterra.
        found.append(bool(re.search(r"(?<![\w#])"+re.escape(t)+r"(?!\w)" if t.startswith("#") else r"(?<!\w)"+re.escape(t)+r"(?!\w)",text)))
    return all(found) if w["mode"] in ("all","phrase") else any(found)
def target_key(url):return hashlib.sha256(url.encode()).hexdigest()
def hit(c,source,rows,detected,method="poll",provider_time=None,watchlist=None):
    ws=watches(c) if watchlist is None else watchlist
    for r in rows:
        if not r:continue
        txt=r.get("_match_text",r.get("title",""))
        for w in ws:
            if not r.get("_matched") and not match(w,txt):continue
            k=target_key(r.get("_event_key",r["url"]))
            h=hashlib.sha256(json.dumps([r["source_id"],r["url"],r.get("title",""),r.get("time"),r.get("language"),r.get("_actor"),r.get("_action"),r.get("_subject"),r.get("_event_key")],ensure_ascii=False,separators=(",",":")).encode()).hexdigest()
            inserted=c.execute("""INSERT INTO watch_hits VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(watch_id,source_id,target_key) DO NOTHING
                """,(w["id"],r["source_id"],k,r["source"],r["url"],r.get("title","")[:250],r.get("language","und"),stamp(parse_ts(r["time"])) if r.get("_date_kind")!="provider_index" and parse_ts(r.get("time")) is not None else None,
                r.get("_provider_time",provider_time),detected,detected,method,h,int(source.get("archive",False)))).rowcount
            if inserted:
                c.execute("""INSERT INTO watch_minute_counts VALUES(?,?,?,1)
                    ON CONFLICT(watch_id,source_id,minute) DO UPDATE SET total=total+1""",
                    (w["id"],r["source_id"],int(detected//60)*60))
            else:
                c.execute("UPDATE watch_hits SET last_seen=max(last_seen,?) WHERE watch_id=? AND source_id=? AND target_key=?",(detected,w["id"],r["source_id"],k))
            c.execute("""INSERT INTO watch_lineage VALUES(?,?,?,?,?,?,?) ON CONFLICT(watch_id,source_id,target_key)
                DO UPDATE SET actor=COALESCE(excluded.actor,watch_lineage.actor),
                  action=CASE WHEN excluded.action='unknown' THEN watch_lineage.action ELSE excluded.action END,
                  subject=COALESCE(excluded.subject,watch_lineage.subject)""",
                (w["id"],r["source_id"],k,r.get("_actor"),r.get("_action","unknown"),r.get("_subject"),r.get("_date_kind","reported")))
def delete_bluesky(c,url):
    # Honor public record deletion; do not retain its text or URL in the watch ledger.
    c.execute("DELETE FROM watch_hits WHERE source_id='bluesky' AND url=?",(url,))
    prune_lineage(c)
    c.execute("DELETE FROM items WHERE source_id='bluesky' AND url=?",(url,))
def delete_event(c,key):
    c.execute("DELETE FROM watch_hits WHERE source_id='bluesky' AND target_key=?",(target_key(key),))
    prune_lineage(c)
def prune_lineage(c):
    c.execute("DELETE FROM watch_lineage WHERE NOT EXISTS (SELECT 1 FROM watch_hits h WHERE h.watch_id=watch_lineage.watch_id AND h.source_id=watch_lineage.source_id AND h.target_key=watch_lineage.target_key)")
def queued(c,source,at,scope=""):
    return c.execute("INSERT INTO source_runs(source_id,queued,state,detail) VALUES(?,?,'queued',?)",(source,at,scope)).lastrowid
def finish(c,run_id,start,end,state,count,detail):
    c.execute("UPDATE source_runs SET started=?,ended=?,state=?,count=?,detail=COALESCE(detail,'') || ' · ' || ? WHERE id=?",(start,end,state,count,str(detail)[:400],run_id))
def stream_state(c,id,state,detail,now=None):
    now=time.time() if now is None else now
    c.execute("INSERT INTO stream_events(source_id,detected,state,detail) VALUES(?,?,?,?)",(id,now,state,str(detail)[:250]))
def cleanup(c,now,cache_hours,history_days):
    c.execute("DELETE FROM watch_hits WHERE (archive=0 AND first_seen<?) OR (archive=1 AND first_seen<?)",(now-cache_hours*3600,now-history_days*86400))
    prune_lineage(c)
    c.execute("DELETE FROM watch_minute_counts WHERE minute<?",(now-history_days*86400,))
    c.execute("DELETE FROM source_runs WHERE queued<?",(now-history_days*86400,))
    c.execute("DELETE FROM stream_events WHERE detected<?",(now-history_days*86400,))
def trace(c,wid="",resolution=60,now=None):
    now=time.time() if now is None else now
    ws=watches(c,False)
    if wid and wid not in {w["id"] for w in ws}:raise ValueError("Seguimiento inexistente")
    resolution=1 if resolution==1 else 60
    where=" WHERE h.watch_id=?" if wid else ""
    args=[wid] if wid else []
    # Display an honest bounded timeline: latest 120 seconds or 120 minutes.
    lower=int(now//resolution)*resolution-119*resolution
    where_bins=(" WHERE watch_id=? AND " if wid else " WHERE ")+"first_seen>=?"
    bins={int(r[0]):r[1] for r in c.execute("SELECT CAST(first_seen/? AS INTEGER)*?,count(*) FROM watch_hits"+where_bins+" GROUP BY 1",[resolution,resolution,*args,lower])}
    if resolution==60:
        bins={int(r[0]):r[1] for r in c.execute("SELECT minute,sum(total) FROM watch_minute_counts WHERE "+("watch_id=? AND " if wid else "")+"minute>=? GROUP BY minute",[*args,lower])}
    daily=[{"date":stamp(r[0])[:10],"count":r[1]} for r in c.execute("SELECT CAST(minute/86400 AS INTEGER)*86400,sum(total) FROM watch_minute_counts"+(" WHERE watch_id=?" if wid else "")+" GROUP BY 1 ORDER BY 1 DESC LIMIT 30",args)]
    events=[]
    join=" FROM watch_hits h LEFT JOIN watch_lineage l USING(watch_id,source_id,target_key)"
    columns="h.*,l.actor,l.action,l.subject,l.date_kind"
    for r in c.execute("SELECT "+columns+join+where+" ORDER BY first_seen DESC LIMIT 100",args):
        d=dict(r);d["detected_at"]=stamp(d["first_seen"]);d["last_detected_at"]=stamp(d["last_seen"])
        p=parse_ts(d["publication"]);pt=parse_ts(d["provider_time"])
        # Negative deltas are not silently coerced to zero.
        d["publication_lag_ms"]=round((d["first_seen"]-p)*1000) if p is not None else None
        d["provider_lag_ms"]=round((d["first_seen"]-pt)*1000) if pt is not None else None
        events.append(d)
    # Earliest retained original declared timestamp per source; NOT global origin.
    origins=[]
    for r in c.execute("SELECT "+columns+join+where+(" AND " if wid else " WHERE ")+"l.action='original' AND h.publication IS NOT NULL ORDER BY h.publication,h.first_seen",args):
        d=dict(r)
        if parse_ts(d["publication"]) is not None and not any(o["source_id"]==d["source_id"] for o in origins):
            origins.append(d)
    runs=[dict(r) for r in c.execute("SELECT * FROM source_runs ORDER BY queued DESC LIMIT 100")]
    stream=[dict(r) for r in c.execute("SELECT * FROM stream_events ORDER BY detected DESC LIMIT 30")]
    return {"watches":ws,"events":events,"daily_counts":daily,"earliest_observed_originals":origins if wid else [],"coverage_note":"Recuentos de detecciones (minuto: agregado sin identidades; segundo: registros retenidos); cero no garantiza ausencia de menciones. Origen más antiguo observado, no primero global.","resolution_seconds":resolution,"bins":[{"at":stamp(t),"count":bins.get(t,0)} for t in range(lower,lower+120*resolution,resolution)],"runs":runs,"stream":stream,"generated_at":stamp(now)}
