#!/usr/bin/env python3
"""AESF Radar GLOBAL — isolated private pilot; Python stdlib core; optional WebSocket dependency."""
import argparse, concurrent.futures as cf, datetime as dt, email.utils, html
from contextlib import contextmanager
import http.server, json, os, re, sqlite3, threading, time, unicodedata
import urllib.error, urllib.parse as up, urllib.request as ur
import xml.etree.ElementTree as ET
from pathlib import Path
import watch_trace as wt

HERE=Path(__file__).resolve().parent
UTC=dt.timezone.utc
MAX_BYTES=3*1024*1024
UA="AESF-RADAR-360-Pilot/1.0 (RSS/API reader; private)"
HOST_GATES={}
GATE_LOCK=threading.Lock()
LIVE_LOCK=threading.Lock()
LIVE_CACHE={}
LAST_LIVE=0.0

class SourceError(Exception):
    def __init__(self,msg,retry=0): super().__init__(msg); self.retry=retry
def iso(t=None): return dt.datetime.fromtimestamp(time.time() if t is None else t,UTC).isoformat()
def normalize(s):
    return "".join(c for c in unicodedata.normalize("NFKD",str(s).casefold()) if not unicodedata.combining(c))
def clean(s,limit=400):
    if not isinstance(s,str): return ""
    return re.sub(r"\s+"," ",html.unescape(re.sub(r"<[^>]+>"," ",s))).strip()[:limit]
def valid_url(s):
    if not isinstance(s,str): return ""
    try:
        p=up.urlsplit(s.strip())
        if p.scheme not in ("https","http") or not p.hostname or p.username or p.password: return ""
        # Remove fragments, not arbitrary query parameters (which may identify content).
        return up.urlunsplit(p._replace(fragment=""))
    except ValueError: return ""
def parse_time(v):
    if not v: return None
    if isinstance(v,(int,float)): return iso(v)
    for parser in (lambda s:dt.datetime.fromisoformat(s.replace("Z","+00:00")),email.utils.parsedate_to_datetime,lambda s:dt.datetime.strptime(s,"%Y%m%dT%H%M%SZ")):
        try:
            d=parser(v)
            return (d if d.tzinfo else d.replace(tzinfo=UTC)).astimezone(UTC).isoformat()
        except (ValueError,TypeError,AttributeError,OverflowError): pass
    return None

class HTTPSOnly(ur.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        if up.urlsplit(newurl).scheme!="https": raise SourceError("Redirección no HTTPS")
        # Never pass bearer credentials to a different host.
        if req.has_header("Authorization") and up.urlsplit(req.full_url).netloc!=up.urlsplit(newurl).netloc:
            raise SourceError("Redirección de API autenticada no permitida")
        return super().redirect_request(req,fp,code,msg,headers,newurl)
OPENER=ur.build_opener(HTTPSOnly())
def retry_after(h):
    value=h.get("Retry-After","")
    try: return min(86400,max(0,int(value)))
    except ValueError:
        try: return min(86400,max(0,int(email.utils.parsedate_to_datetime(value).timestamp()-time.time())))
        except Exception: return 0
def request(url,headers=None):
    if up.urlsplit(url).scheme!="https": raise SourceError("Endpoint no HTTPS")
    host=up.urlsplit(url).hostname
    with GATE_LOCK: gate=HOST_GATES.setdefault(host,threading.Lock())
    with gate:
        # Only one request per host at a time; spare shared servers.
        req=ur.Request(url,headers={"User-Agent":UA,"Accept":"application/json, application/rss+xml, application/atom+xml, application/xml, text/xml;q=0.9",**(headers or {})})
        try:
            with OPENER.open(req,timeout=12) as res:
                raw=res.read(MAX_BYTES+1)
                if len(raw)>MAX_BYTES: raise SourceError("Respuesta demasiado grande")
                return raw,dict(res.headers),res.status
        except urllib.error.HTTPError as e:
            if e.code==304: return b"",dict(e.headers),304
            raise SourceError("HTTP "+str(e.code),retry_after(e.headers)) from None
        except (urllib.error.URLError,TimeoutError,OSError) as e:
            raise SourceError("Red / timeout") from None
        finally: time.sleep(0.7)
def get_json(url,headers=None):
    raw,_,status=request(url,headers)
    try: return json.loads(raw)
    except (ValueError,UnicodeError): raise SourceError("JSON inválido") from None
def api_url(base,params): return base+"?"+up.urlencode(params)
def array(obj,key=None):
    rows=obj.get(key) if isinstance(obj,dict) and key else obj if key is None else None
    if not isinstance(rows,list): raise SourceError("Esquema de respuesta inválido")
    return rows
def item(s,title,url,date=None,lang=None,source=None):
    title=clean(title,250); url=valid_url(url)
    if not title or not url: return None
    # Link + short title only; no full articles, no author dossiers/media.
    return {"source_id":s["id"],"source":source or s["name"],"type":s["type"],"title":title,"url":url,"time":parse_time(date),"language":lang if isinstance(lang,str) and lang else s.get("language","und"),"region":s.get("region","INT")}
def tag(x): return x.tag.rsplit("}",1)[-1].lower()
def field(el,names):
    for x in el:
        if tag(x) in names:
            return "".join(x.itertext()).strip()
    return ""
def parse_feed(s,raw):
    if b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper(): raise SourceError("DTD/entidades no permitidas")
    try: root=ET.fromstring(raw)
    except ET.ParseError: raise SourceError("RSS/XML inválido") from None
    kind=tag(root)
    if kind not in ("rss","rdf","feed"): raise SourceError("No es RSS/Atom")
    if kind=="rss" and not any(tag(x)=="channel" for x in root): raise SourceError("RSS sin canal")
    rows=[]; invalid=0
    for e in root.iter():
        if tag(e) not in ("item","entry"): continue
        link=""
        for x in e:
            if tag(x)=="link":
                if x.attrib.get("rel","alternate")=="alternate": link=x.attrib.get("href") or (x.text or ""); break
        r=item(s,field(e,{"title"}),link,field(e,{"pubdate","published","updated","date"}),e.attrib.get("{http://www.w3.org/XML/1998/namespace}lang"))
        if r: rows.append(r)
        else: invalid+=1
    return rows,invalid

def queries(source,topics):
    # Bounded by configuration; no exhaustive crawl or hidden pagination.
    return [q.strip()[:120] for q in topics if isinstance(q,str) and q.strip()][:3]
def collect_api(s,topic):
    k=s["kind"]; headers={}; q=topic
    if k=="gdelt":
        data=get_json(api_url("https://api.gdeltproject.org/api/v2/doc/doc",{"query":q,"mode":"artlist","maxrecords":50,"sort":"datedesc","format":"json","timespan":"7d"}))
        out=[]
        for r in array(data,"articles"):
            if not isinstance(r,dict):continue
            row=item(s,r.get("title"),r.get("url"),r.get("seendate"),r.get("language"),r.get("domain"))
            if row:row.update(_date_kind="provider_index",_provider_time=row["time"])
            out.append(row)
        return out
    if k=="bluesky":
        data=get_json(api_url("https://public.api.bsky.app/xrpc/app.bsky.feed.searchPosts",{"q":q,"limit":25,"sort":"latest"}))
        out=[]
        for r in array(data,"posts"):
            if not isinstance(r,dict) or not isinstance(r.get("record"),dict): out.append(None);continue
            rec=r["record"]; uri=r.get("uri","")
            parts=uri.split("/")
            if len(parts)<5 or not uri.startswith("at://"):out.append(None);continue
            langs=rec.get("langs",[])
            row=item(s,rec.get("text") or "Publicación",f"https://bsky.app/profile/{up.quote(parts[2],safe=':')}/post/{up.quote(parts[-1],safe='')}",rec.get("createdAt"),langs[0] if isinstance(langs,list) and langs else None)
            if row:
                embed=rec.get("embed") or {}
                quoted=embed.get("$type") in ("app.bsky.embed.record","app.bsky.embed.recordWithMedia")
                row.update(_actor=parts[2],_action="reply" if rec.get("reply") else "quote" if quoted else "original",_match_text=rec.get("text",""),_provider_time=parse_time(r.get("indexedAt")),_date_kind="reported")
            out.append(row)
        return out
    if k=="mastodon":
        # Mastodon public hashtag timeline, not a full-text firehose.
        hashtag=q.lstrip("#")
        if not re.fullmatch(r"[\w]{1,60}",hashtag,re.UNICODE): raise SourceError("Solo etiquetas individuales en este conector")
        data=get_json(api_url(s["host"]+"/api/v1/timelines/tag/"+up.quote(hashtag,safe=""),{"limit":20}))
        out=[]
        for r in array(data):
            if not isinstance(r,dict) or r.get("visibility")!="public":continue
            row=item(s,r.get("content") or "Publicación",r.get("url"),r.get("created_at"),r.get("language"))
            if row:
                row.update(_actor=(r.get("account") or {}).get("acct"),_action="repost" if r.get("reblog") else "reply" if r.get("in_reply_to_id") else "original",_match_text=clean(r.get("content",""),10000))
            out.append(row)
        return out
    if k=="youtube":
        key=credential("YOUTUBE_API_KEY")
        data=get_json(api_url("https://www.googleapis.com/youtube/v3/search",{"key":key,"part":"snippet","type":"video","q":q,"maxResults":15,"order":"date"}))
        return [item(s,r.get("snippet",{}).get("title"),"https://www.youtube.com/watch?v="+r.get("id",{}).get("videoId",""),r.get("snippet",{}).get("publishedAt")) for r in array(data,"items") if isinstance(r,dict) and r.get("id",{}).get("videoId")]
    if k=="x":
        # Unreachable in zero_cost mode, even if a credential has been configured.
        raise SourceError("Bloqueado por política de coste cero")
    if k in ("facebook","instagram"):
        version=os.environ.get("META_GRAPH_VERSION","")
        if not re.fullmatch(r"v\d{1,2}\.\d",version): raise SourceError("META_GRAPH_VERSION no configurada")
        token=credential("META_ACCESS_TOKEN"); h={"Authorization":"Bearer "+token}
        base="https://graph.facebook.com/"+version
        if k=="facebook":
            out=[]
            for pid in s.get("pages",[])[:5]:
                if not str(pid).isdigit(): raise SourceError("ID de página inválido")
                data=get_json(api_url(base+"/"+str(pid)+"/posts",{"fields":"id,message,permalink_url,created_time","limit":20}),h)
                out += [item(s,r.get("message") or "Publicación de página",r.get("permalink_url"),r.get("created_time")) for r in array(data,"data") if isinstance(r,dict)]
            return out
        uid=credential("META_IG_USER_ID")
        if not uid.isdigit(): raise SourceError("ID profesional Instagram inválido")
        if not re.fullmatch(r"[\w]{1,60}",q,re.UNICODE): raise SourceError("Instagram: solo hashtag aprobado")
        lookup=get_json(api_url(base+"/ig_hashtag_search",{"user_id":uid,"q":q}),h)
        rows=array(lookup,"data")
        if not rows:return []
        hashtag=str(rows[0].get("id",""))
        if not hashtag.isdigit(): raise SourceError("ID hashtag inválido")
        data=get_json(api_url(base+"/"+hashtag+"/recent_media",{"user_id":uid,"fields":"id,caption,permalink,timestamp","limit":20}),h)
        return [item(s,r.get("caption") or "Publicación",r.get("permalink"),r.get("timestamp")) for r in array(data,"data") if isinstance(r,dict)]
    raise SourceError("Conector no disponible")
def credential(name):
    value=os.environ.get(name,"").strip()
    if not value: raise SourceError("Credencial no configurada: "+name)
    return value
def blocked(s,cfg):
    if s["kind"]=="x": return "Bloqueado: API de pago; coste cero"
    if not s.get("enabled"): return "Pendiente / no activada"
    if s["kind"]=="candidate": return "Pendiente de integración y autorización"
    if s["kind"] in ("youtube","facebook","instagram"):
        if not s.get("access_reviewed") or os.getenv("RADAR_APPROVED_APIS")!="1":
            return "Pendiente de revisión de permisos y cuota"
        if s["kind"]=="facebook" and not s.get("pages"):return "Faltan páginas autorizadas"
        if s["kind"]=="instagram" and not s.get("tags"):return "Faltan etiquetas autorizadas"
    if s["kind"]=="youtube_rss" and not s.get("channels"):return "Faltan canales RSS"
    return None

def collect(s,cfg,prev):
    if s["kind"]=="rss":
        headers={}
        if prev.get("etag"):headers["If-None-Match"]=prev["etag"]
        if prev.get("modified"):headers["If-Modified-Since"]=prev["modified"]
        raw,h,status=request(s["url"],headers)
        if status==304:return None,0,{"etag":prev.get("etag"),"modified":prev.get("modified")}
        rows,invalid=parse_feed(s,raw)
        return rows,invalid,{"etag":next((v for k,v in h.items() if k.lower()=="etag"),None),"modified":next((v for k,v in h.items() if k.lower()=="last-modified"),None)}
    if s["kind"]=="youtube_rss":
        rows=[];bad=0;issues=[]
        for ch in s.get("channels",[])[:10]:
            try:
                if not re.fullmatch(r"UC[0-9A-Za-z_-]{22}",ch):raise SourceError("ID de canal inválido")
                raw,_,_=request(api_url("https://www.youtube.com/feeds/videos.xml",{"channel_id":ch}))
                results,n=parse_feed(s,raw);rows+=results;bad+=n
            except SourceError as e:issues.append(str(e))
        if issues and not rows:raise SourceError(issues[0])
        return rows,bad,{"issues":issues}
    topics=queries(s,s.get("tags",cfg["topics"]) if s["kind"]=="instagram" else cfg["topics"])
    if s["kind"]=="facebook":topics=["pages"]
    rows=[];issues=[];retry=0;success=0
    for q in topics:
        try: rows+=collect_api(s,q);success+=1
        except SourceError as e:
            issues.append(str(e));retry=max(retry,e.retry)
            if str(e) in ("HTTP 401","HTTP 403","HTTP 429") or e.retry:break
    if not success: raise SourceError(issues[0] if issues else "Sin consultas configuradas",retry)
    return [r for r in rows if r],sum(r is None for r in rows),{"issues":issues,"retry":retry}

SCHEMA="""
CREATE TABLE IF NOT EXISTS items(source_id TEXT NOT NULL,url TEXT NOT NULL,source TEXT,type TEXT,title TEXT,time TEXT,language TEXT,region TEXT,seen REAL NOT NULL,archive INTEGER NOT NULL,haystack TEXT NOT NULL,PRIMARY KEY(source_id,url));
CREATE INDEX IF NOT EXISTS items_seen ON items(seen);
CREATE TABLE IF NOT EXISTS health(id TEXT PRIMARY KEY,payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY,value TEXT);
"""
@contextmanager
def db(path):
    c=sqlite3.connect(path,timeout=15);c.row_factory=sqlite3.Row
    try:
        c.execute("PRAGMA journal_mode=WAL");c.executescript(SCHEMA+wt.SCHEMA)
        with c:yield c
    finally:c.close()
def health(c):
    return {r["id"]:json.loads(r["payload"]) for r in c.execute("SELECT id,payload FROM health")}
def put_health(c,id,h): c.execute("INSERT OR REPLACE INTO health VALUES (?,?)",(id,json.dumps(h,ensure_ascii=False)))
def save_rows(c,s,rows,now):
    for r in rows:
        c.execute("""INSERT INTO items VALUES(?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(source_id,url) DO UPDATE SET
          source=excluded.source,type=excluded.type,title=excluded.title,time=COALESCE(excluded.time,items.time),language=excluded.language,region=excluded.region,seen=excluded.seen,haystack=excluded.haystack""",
          (r["source_id"],r["url"],r["source"],r["type"],r["title"],r["time"],r["language"],r["region"],now,int(s.get("archive",False)),normalize(" ".join([r["title"],r["source"],r["language"],r["region"]]))))
def capture_one(s,cfg,prev):
    start=time.time()
    try:
        rows,bad,extra=collect(s,cfg,prev)
        return rows,bad,extra,None,start,time.time()
    except SourceError as e:return [],0,{},e,start,time.time()
    except Exception:return [],0,{},SourceError("Error inesperado del conector"),start,time.time()
def cycle(path,cfg,*,now=None):
    now=time.time() if now is None else now
    with db(path) as c:
        previous=health(c)
        # Interrupted attempts are preserved as explicit coverage gaps.
        c.execute("UPDATE source_runs SET state='interrupted',detail='Proceso interrumpido: resultado no confirmado' WHERE state='queued'")
        ws=wt.watches(c,False)
        for w in cfg.get("default_watches",[]):
            if wt.make_watch(w["label"],w["mode"],w["terms"])["id"] not in {x["id"] for x in ws}:
                wt.add_watch(c,w["label"],w["mode"],w["terms"])
        ws=wt.watches(c)
    # Rotate monitored keywords through bounded scheduled API queries.
    topics=list(dict.fromkeys(cfg["topics"]+[t for w in ws for t in w["terms"]]))
    scheduled=[]
    with db(path) as c:
        for s in cfg["sources"]:
            p=previous.get(s["id"],{})
            reason=blocked(s,cfg)
            if reason:
                put_health(c,s["id"],{**p,"id":s["id"],"name":s["name"],"state":"blocked","detail":reason,"language":s["language"],"region":s["region"]})
            elif p.get("state")=="blocked" or now>=p.get("next_due",0):
                shift=p.get("topic_cursor",0)%max(len(topics),1)
                selected=(topics[shift:]+topics[:shift])[:3]
                source_cfg={**cfg,"topics":selected}
                scope="RSS/canales" if s["kind"] in ("rss","youtube_rss") else "Consultas previstas: "+", ".join(selected)
                scheduled.append((s,p,wt.queued(c,s["id"],time.time(),scope),source_cfg, (shift+len(selected))%max(len(topics),1)))
                put_health(c,s["id"],{**p,"id":s["id"],"name":s["name"],"state":"pending","detail":"Consultando…","language":s["language"],"region":s["region"]})
        c.commit()
    with cf.ThreadPoolExecutor(max_workers=cfg["max_workers"]) as executor:
        futures={executor.submit(capture_one,s,scfg,p):(s,p,rid,next_topic) for s,p,rid,scfg,next_topic in scheduled}
        for f in cf.as_completed(futures):
            s,p,rid,next_topic=futures[f];rows,bad,extra,err,started,finished=f.result()
            with db(path) as c:
                h={**p,"id":s["id"],"name":s["name"],"language":s["language"],"region":s["region"],"last_attempt":iso(now)}
                interval=s["minutes"]*60
                if err:
                    failures=p.get("failures",0)+1
                    h.update(state="error",detail=str(err),failures=failures,next_due=now+max(interval,min(86400,60*2**min(failures,10)),err.retry))
                elif rows is None:
                    c.execute("UPDATE items SET seen=? WHERE source_id=? AND archive=0",(now,s["id"]))
                    # 304 is an actual success, not "0 results".
                    h.update(state=p.get("state") if p.get("state") in ("ok","empty","partial") else "ok",detail="Sin cambios (HTTP 304)",last_success=iso(now),failures=0,next_due=now+interval,**extra)
                else:
                    partial=bad or extra.get("issues")
                    # Private RSS cache is the latest feed, not an archive.
                    if s["kind"]=="rss" and not s.get("archive") and not partial:
                        c.execute("DELETE FROM items WHERE source_id=? AND archive=0",(s["id"],))
                    save_rows(c,s,rows,now)
                    wt.hit(c,s,rows,finished)
                    h.update(state="partial" if partial else "ok" if rows else "empty",detail=("Cobertura parcial: "+str(bad)+" registros inválidos; "+", ".join(extra.get("issues",[]))) if partial else str(len(rows))+" elementos recibidos",count=len(rows),last_success=iso(now),failures=0,next_due=now+max(interval,extra.get("retry",0)),etag=extra.get("etag"),modified=extra.get("modified"))
                if not err:h["topic_cursor"]=next_topic
                wt.finish(c,rid,started,finished,h["state"],len(rows) if rows is not None and not err else None,h["detail"])
                put_health(c,s["id"],h);c.commit()
    with db(path) as c:
        # Expire private caches; keep eligible institutional metadata separately.
        c.execute("DELETE FROM items WHERE (archive=0 AND seen<?) OR (archive=1 AND seen<?)",(now-cfg["cache_hours"]*3600,now-cfg["history_days"]*86400))
        wt.cleanup(c,now,cfg["cache_hours"],cfg["history_days"])
        c.execute("INSERT OR REPLACE INTO meta VALUES('last_cycle',?)",(iso(now),))
    return len(scheduled)
def groups(query,cfg):
    q=normalize(query.strip())
    aliases={normalize(k):[normalize(k),*[normalize(v) for v in vals]] for k,vals in cfg.get("aliases",{}).items()}
    for vals in aliases.values():
        if q in vals:return [list(dict.fromkeys(vals))]
    return [list(dict.fromkeys(next((v for v in aliases.values() if tok in v),[tok]))) for tok in q.split()[:10]]
def local_search(path,cfg,q,language="all",limit=150):
    g=groups(q,cfg);args=[];where=[]
    for group in g:
        where.append("("+" OR ".join("instr(haystack,?)>0" for _ in group)+")");args+=group
    if language!="all":
        # Common API language names may be reported in English, not ISO codes.
        langs={"es":"spanish","de":"german","en":"english","fr":"french","pt":"portuguese","gl":"galician","ar":"arabic","zh":"chinese","ja":"japanese","ru":"russian","it":"italian"}
        where.append("(lower(language)=? OR lower(language)=? OR lower(language) LIKE ?)");args += [language,langs.get(language,language),language+"-%"]
    with db(path) as c:
        rows=[dict(r) for r in c.execute("SELECT source_id,source,type,title,url,time,language,region,seen FROM items"+(" WHERE "+" AND ".join(where) if where else "")+" ORDER BY COALESCE(time,'') DESC,seen DESC LIMIT ?",[*args,limit*3])]
        statuses=health(c); last=c.execute("SELECT value FROM meta WHERE key='last_cycle'").fetchone()
    out=[];seen=set()
    for r in rows:
        if r["url"] not in seen:out.append(r);seen.add(r["url"])
    return out[:limit],list(statuses.values()),last[0] if last else None
def live_search(cfg,q):
    # Global throttle and cache; no persistent storage of ad-hoc social queries.
    global LAST_LIVE
    key=normalize(q)
    with LIVE_LOCK:
        now=time.monotonic()
        for k in list(LIVE_CACHE):
            if now-LIVE_CACHE[k][0]>120:del LIVE_CACHE[k]
        if key in LIVE_CACHE:return LIVE_CACHE[key][1]
        if now-LAST_LIVE<30:return {"items":[],"sources":[{"name":"Consulta internacional","state":"partial","detail":"Límite: espera 30 s entre consultas en directo"}]}
        LAST_LIVE=now
    ss=[s for s in cfg["sources"] if s["id"] in ("gdelt","bluesky","mastodon") and not blocked(s,cfg)]
    items=[];statuses=[]
    with cf.ThreadPoolExecutor(max_workers=3) as pool:
        fs={pool.submit(collect_api,s,q):s for s in ss}
        for f in cf.as_completed(fs):
            s=fs[f]
            try:
                rows=f.result();valid=[r for r in rows if r];items+=valid
                statuses.append({"name":s["name"],"state":"partial" if len(valid)!=len(rows) else "ok" if valid else "empty","detail":str(len(valid))+" coincidencias en directo"})
            except SourceError as e:statuses.append({"name":s["name"],"state":"error","detail":str(e)})
            except Exception:statuses.append({"name":s["name"],"state":"error","detail":"Error inesperado"})
    res={"items":items,"sources":statuses}
    with LIVE_LOCK:LIVE_CACHE[key]=(time.monotonic(),res)
    return res

def import_history(path,filename):
    data=json.loads(Path(filename).read_text());rows=data.get("items") if isinstance(data,dict) else data
    if not isinstance(rows,list):raise ValueError("Histórico inválido")
    count=0
    with db(path) as c:
        for r in rows:
            if not isinstance(r,dict):continue
            s={"id":"legacy_"+str(r.get("source_id","unknown"))[:50],"name":str(r.get("source","Histórico"))[:100],"type":str(r.get("type","WEB"))[:50],"archive":True}
            x=item(s,r.get("title"),r.get("url"),r.get("time"),r.get("language"))
            if x:save_rows(c,s,[x],time.time());count+=1
    return count

def serve(path,cfg,port):
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self,fmt,*args):pass # avoid logging personal queries/tokens
        def reply(self,status,body,content_type):
            self.send_response(status);self.send_header("Content-Type",content_type);self.send_header("Cache-Control","no-store");self.send_header("X-Content-Type-Options","nosniff");self.send_header("Referrer-Policy","no-referrer");self.send_header("Content-Length",str(len(body)));self.end_headers()
            try:self.wfile.write(body)
            except (BrokenPipeError,ConnectionResetError):pass
        def json(self,status,obj):self.reply(status,json.dumps(obj,ensure_ascii=False).encode(),"application/json; charset=utf-8")
        def permitted(self):
            return self.headers.get("Sec-Fetch-Site")!="cross-site" and self.headers.get("Host","").split(":")[0] in ("127.0.0.1","localhost")
        def do_POST(self):
            if not self.permitted():return self.json(403,{"error":"Solo acceso local/túnel SSH"})
            if self.path!="/api/watch":return self.json(404,{"error":"No existe"})
            if self.headers.get("Origin") not in (None,"http://"+self.headers.get("Host","")):return self.json(403,{"error":"Origen inválido"})
            try:
                n=int(self.headers.get("Content-Length","0"))
                if not 0<n<=4096 or self.headers.get("Content-Type","").split(";")[0]!="application/json":raise ValueError("Solicitud inválida")
                p=json.loads(self.rfile.read(n))
                with db(path) as c:
                    w=wt.add_watch(c,p.get("label",""),p.get("mode","all"),p.get("terms",[]))
                return self.json(201,w)
            except (ValueError,TypeError,AttributeError,UnicodeError) as e:return self.json(400,{"error":"Seguimiento inválido o límite alcanzado"})
        def do_GET(self):
            if not self.permitted():
                return self.json(403,{"error":"Solo acceso local/túnel SSH"})
            u=up.urlsplit(self.path);p=up.parse_qs(u.query);q=p.get("q",[""])[0].strip();lang=p.get("lang",["all"])[0]
            if len(q)>120 or not re.fullmatch(r"(all|[a-z]{2,3})",lang):return self.json(400,{"error":"Consulta o idioma inválido"})
            if u.path=="/":return self.reply(200,(HERE/"index.html").read_bytes(),"text/html; charset=utf-8")
            if u.path=="/api/search":
                rows,statuses,last=local_search(path,cfg,q,lang)
                return self.json(200,{"items":rows,"sources":statuses,"last_cycle":last})
            if u.path=="/api/live":
                if not q:return self.json(400,{"error":"Escribe una consulta"})
                return self.json(200,live_search(cfg,q))
            if u.path=="/api/trace":
                try:
                    with db(path) as c:result=wt.trace(c,p.get("watch",[""])[0],int(p.get("resolution",["60"])[0]))
                    return self.json(200,result)
                except ValueError:return self.json(400,{"error":"Filtro de seguimiento inválido"})
            if u.path=="/api/health":
                _,status,last=local_search(path,cfg,"",limit=1)
                return self.json(200,{"last_cycle":last,"sources":status,"catalog_count":len(cfg["sources"])})
            return self.json(404,{"error":"No existe"})
    server=http.server.ThreadingHTTPServer(("127.0.0.1",port),Handler)
    print("Radar piloto privado: http://127.0.0.1:"+str(port),flush=True)
    server.serve_forever()

def load_config(path):
    cfg=json.loads(Path(path).read_text());ids=[s["id"] for s in cfg["sources"]]
    if len(set(ids))!=len(ids) or any(not re.fullmatch(r"[a-z0-9_]+",i) for i in ids):raise ValueError("IDs inválidos/duplicados")
    if cfg.get("zero_cost") is not True:raise ValueError("Este piloto solo admite zero_cost=true")
    return cfg
def main():
    a=argparse.ArgumentParser();a.add_argument("command",choices=["once","serve","daemon","import","health"])
    a.add_argument("--config",default=str(HERE/"catalog.json"));a.add_argument("--db",default=str(Path.home()/".local/state/aesf-radar360/radar.sqlite3"));a.add_argument("--port",type=int,default=8765);a.add_argument("--history")
    args=a.parse_args();cfg=load_config(args.config);path=Path(args.db);path.parent.mkdir(parents=True,exist_ok=True)
    with db(path):pass
    if args.command=="import":print("Importados:",import_history(path,args.history));return
    if args.command=="once":print("Fuentes consultadas:",cycle(path,cfg));return
    if args.command=="health":
        _,status,last=local_search(path,cfg,"",limit=1);print(json.dumps({"last_cycle":last,"sources":status},ensure_ascii=False,indent=2));return
    if args.command=="daemon":
        def loop():
            while True:
                started=time.monotonic()
                try: print("Ciclo",iso(),"fuentes:",cycle(path,cfg),flush=True)
                except Exception: print("Error de ciclo; se conserva DB existente",flush=True)
                time.sleep(max(1,cfg["poll_interval_seconds"]-(time.monotonic()-started)))
        threading.Thread(target=loop,daemon=True).start()
        if cfg.get("jetstream",{}).get("enabled"):
            import jetstream
            threading.Thread(target=jetstream.run,args=(path,cfg),daemon=True).start()
    serve(path,cfg,args.port)
if __name__=="__main__":main()
