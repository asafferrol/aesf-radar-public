"""Optional legacy public Bluesky Jetstream client. No auth, no history/profile crawl."""
import asyncio
import json
import re
import time
from urllib.parse import urlencode
import watch_trace as wt

ENDPOINT="wss://jetstream1.us-east.bsky.network/subscribe"
POST="app.bsky.feed.post"
REPOST="app.bsky.feed.repost"
def at_uri(did,col,key):
    if not isinstance(did,str) or not re.fullmatch(r"did:[a-z]+:[A-Za-z0-9._:%-]+",did):return None
    if not isinstance(key,str) or not re.fullmatch(r"[A-Za-z0-9._~:-]{1,512}",key):return None
    return f"at://{did}/{col}/{key}"
def post_url(uri):
    if not isinstance(uri,str):return None
    m=re.fullmatch(r"at://(did:[a-z]+:[A-Za-z0-9._:%-]+)/app\.bsky\.feed\.post/([A-Za-z0-9._~:-]{1,512})",uri)
    return f"https://bsky.app/profile/{m[1]}/post/{m[2]}" if m else None
def event_parts(e):
    if not isinstance(e,dict) or e.get("kind")!="commit":return None
    c=e.get("commit")
    if not isinstance(c,dict):return None
    col=c.get("collection")
    if col not in (POST,REPOST):return None
    uri=at_uri(e.get("did"),col,c.get("rkey"))
    if not uri:return None
    return c,col,uri
def process_event(c,source,e,detected,ws):
    parts=event_parts(e)
    if not parts:return
    commit,col,uri=parts
    op=commit.get("operation")
    if op=="delete":
        if col==POST:wt.delete_bluesky(c,post_url(uri))
        else:wt.delete_event(c,uri)
        return
    rec=commit.get("record")
    if op not in ("create","update") or not isinstance(rec,dict):return
    publication=rec.get("createdAt") if wt.parse_ts(rec.get("createdAt")) is not None else None
    ts=e.get("time_us")
    provider=wt.stamp(ts/1e6) if isinstance(ts,int) and 0<ts<10**16 else None
    base={"source_id":"bluesky","source":source["name"],"language":"und","time":publication,"_actor":e["did"],"_provider_time":provider,"_date_kind":"reported"}
    if col==POST:
        text=rec.get("text")
        if not isinstance(text,str) or not text:return
        url=post_url(uri);embed=rec.get("embed") or {}
        sub=embed.get("record") or {};sub=sub.get("record",sub) if isinstance(sub,dict) else {}
        quoted=embed.get("$type") in ("app.bsky.embed.record","app.bsky.embed.recordWithMedia")
        reply=(rec.get("reply") or {}).get("parent") or {}
        lang=rec.get("langs") or []
        row={**base,"url":url,"title":text[:250],"_match_text":text,"language":lang[0] if isinstance(lang,list) and lang else "und",
             "_action":"reply" if rec.get("reply") else "quote" if quoted else "original",
             "_subject":post_url(reply.get("uri") or sub.get("uri"))}
        wt.hit(c,source,[row],detected,"jetstream",watchlist=ws)
    else:
        subject=post_url((rec.get("subject") or {}).get("uri"))
        if not subject:return
        # A repost has no hashtag text of its own. Only attribute it when the
        # original is already a retained match; never infer a complete graph.
        matches=c.execute("SELECT watch_id,title,language FROM watch_hits WHERE source_id='bluesky' AND target_key=?",(wt.target_key(subject),)).fetchall()
        lookup={w["id"]:w for w in ws}
        for m in matches:
            if m["watch_id"] not in lookup:continue
            row={**base,"url":subject,"title":m["title"],"language":m["language"],"_event_key":uri,
                 "_action":"repost","_subject":subject,"_matched":True}
            wt.hit(c,source,[row],detected,"jetstream",watchlist=[lookup[m["watch_id"]]])
def run(path,cfg):
    import radar
    source=next(s for s in cfg["sources"] if s["id"]=="bluesky")
    try:import websockets
    except ImportError:
        with radar.db(path) as c:wt.stream_state(c,"bluesky","blocked","Falta python3-websockets; sin capturas simultáneas")
        return
    async def pump():
        delay=5
        while True:
            with radar.db(path) as c:
                ws=wt.watches(c)
                row=c.execute("SELECT value FROM meta WHERE key='jetstream_v1_cursor'").fetchone()
                cursor=int(row[0]) if row else None
            if not ws:
                await asyncio.sleep(5);continue
            # Reconnection replay is best-effort, not a complete historical archive.
            params=[("wantedCollections",POST),("wantedCollections",REPOST)]
            if cursor:params.append(("cursor",max(0,cursor-2_000_000)))
            try:
                async with websockets.connect(ENDPOINT+"?"+urlencode(params),open_timeout=15,ping_interval=20,ping_timeout=20,max_size=1024*1024,max_queue=64) as sock:
                    with radar.db(path) as c:wt.stream_state(c,"bluesky","connected","Conexión pública; continuidad no garantizada")
                    delay=5;last=time.monotonic();batch=[];new_ids=set()
                    def refresh(c):
                        nonlocal ws,known,keys
                        ws=wt.watches(c)
                        known={r[0] for r in c.execute("SELECT DISTINCT url FROM watch_hits WHERE source_id='bluesky'")}
                        keys={r[0] for r in c.execute("SELECT DISTINCT target_key FROM watch_hits WHERE source_id='bluesky'")}
                    known=set();keys=set()
                    with radar.db(path) as c:refresh(c)
                    while True:
                        raw=await asyncio.wait_for(sock.recv(),timeout=45)
                        now=time.time();e=json.loads(raw)
                        parts=event_parts(e)
                        ts=e.get("time_us") if isinstance(e,dict) else None
                        if isinstance(ts,int):cursor=max(cursor or 0,ts)
                        if parts:
                            commit,col,uri=parts;rec=commit.get("record") or {};op=commit.get("operation")
                            if op=="delete":
                                candidate=post_url(uri) in known if col==POST else wt.target_key(uri) in keys or uri in new_ids
                            elif col==POST:
                                candidate=post_url(uri) in known or any(wt.match(w,rec.get("text","")) for w in ws)
                                if candidate:known.add(post_url(uri))
                            else:candidate=post_url((rec.get("subject") or {}).get("uri")) in known
                            if candidate:batch.append((e,now));new_ids.add(uri)
                        if time.monotonic()-last>=1 or len(batch)>=200:
                            with radar.db(path) as c:
                                for event,at in batch:process_event(c,source,event,at,ws)
                                if cursor:c.execute("INSERT OR REPLACE INTO meta VALUES('jetstream_v1_cursor',?)",(str(cursor),))
                                c.commit();refresh(c)
                            batch.clear();new_ids.clear();last=time.monotonic()
                            if not ws:break
            except Exception as exc:
                with radar.db(path) as c:wt.stream_state(c,"bluesky","gap","Flujo interrumpido: "+type(exc).__name__+"; reintento desde cursor confirmado si disponible")
                await asyncio.sleep(delay);delay=min(300,delay*2)
    asyncio.run(pump())
