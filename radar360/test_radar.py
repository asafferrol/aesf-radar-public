import copy, json, os, tempfile, time, unittest
from pathlib import Path
from unittest.mock import patch
import radar
CFG=radar.load_config(radar.HERE/"catalog.json")
def src(id):return copy.deepcopy(next(s for s in CFG["sources"] if s["id"]==id))
def record(s,title="Vivienda Ferrol",url="https://example.org/a",date="2026-12-29T12:00:00Z"):return radar.item(s,title,url,date)
def config(*sources):
    cfg=copy.deepcopy(CFG);cfg["sources"]=list(sources);cfg["max_workers"]=2
    return cfg
class Radar(unittest.TestCase):
    def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/"test.sqlite"
    def tearDown(self):self.tmp.cleanup()
    def test_catalog(self):
        self.assertEqual(len(CFG["sources"]),80)
        self.assertEqual(sum(s["enabled"] for s in CFG["sources"]),43)
        self.assertTrue(all(not s.get("enabled") for s in CFG["sources"] if s["kind"]=="candidate"))
    def test_cost_guard(self):
        s=src("x");s["enabled"]=True
        with patch.dict(os.environ,{"X_BEARER_TOKEN":"test","RADAR_APPROVED_APIS":"1"}):
            self.assertIn("coste cero",radar.blocked(s,CFG))
            with self.assertRaises(radar.SourceError):radar.collect_api(s,"Ferrol")
    def test_meta_credentials_guard(self):
        for id in ["facebook","instagram","youtube_search"]:
            s=src(id);s["enabled"]=True
            with patch.dict(os.environ,{"RADAR_APPROVED_APIS":"0"}):
                self.assertIn("revisión",radar.blocked(s,CFG))
    def test_rss(self):
        s=src("dog");rows,bad=radar.parse_feed(s,b'<rss><channel><item><title>A &amp; B</title><link>https://example.org/a</link><pubDate>Tue, 29 Dec 2026 10:00:00 GMT</pubDate></item></channel></rss>')
        self.assertEqual(rows[0]["title"],"A & B");self.assertEqual(rows[0]["time"],"2026-12-29T10:00:00+00:00");self.assertEqual(bad,0)
    def test_atom(self):
        raw=b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Heilbronn</title><link rel="alternate" href="https://example.org/item"/><updated>2026-12-29T12:00:00Z</updated></entry></feed>'
        rows,bad=radar.parse_feed(src("dw_de"),raw);self.assertEqual(len(rows),1);self.assertEqual(bad,0)
    def test_empty_vs_invalid_feed(self):
        self.assertEqual(radar.parse_feed(src("bbc_world"),b"<rss><channel/></rss>"),([],0))
        for bad in (b"<html></html>",b"<rss/>",b"<rss><channel>",b'<!DOCTYPE a [<!ENTITY x "z">]><rss><channel/></rss>'):
            with self.assertRaises(radar.SourceError):radar.parse_feed(src("bbc_world"),bad)
    def test_bad_rows(self):
        rows,bad=radar.parse_feed(src("bbc_world"),b'<rss><channel><item><title>bad</title><link>javascript:alert(1)</link></item><item><title>ok</title><link>https://example.org/a</link></item></channel></rss>')
        self.assertEqual(len(rows),1);self.assertEqual(bad,1)
    def test_gdelt(self):
        with patch.object(radar,"get_json",return_value={"articles":[{"title":"Heilbronn","url":"https://example.org/de","seendate":"20261229T120000Z","language":"German"}]}) as request:
            rows=radar.collect_api(src("gdelt"),"Heilbronn")
            self.assertEqual(rows[0]["time"],"2026-12-29T12:00:00+00:00")
            self.assertIn("query=Heilbronn",request.call_args.args[0])
    def test_bluesky(self):
        with patch.object(radar,"get_json",return_value={"posts":[{"uri":"at://did:plc:a/app.bsky.feed.post/abc","record":{"text":"Ferrol","langs":["gl"],"createdAt":"2026-12-29T12:00:00Z"}}]}):
            r=radar.collect_api(src("bluesky"),"Ferrol")[0]
            self.assertEqual(r["language"],"gl");self.assertEqual(r["url"],"https://bsky.app/profile/did:plc:a/post/abc");self.assertNotIn("author",r)
    def test_mastodon_public_only(self):
        with patch.object(radar,"get_json",return_value=[{"visibility":"private","content":"no","url":"https://example.org/private"},{"visibility":"public","content":"<p>Ferrol</p>","url":"https://example.org/public","language":"gl"}]):
            rows=radar.collect_api(src("mastodon"),"Ferrol");self.assertEqual(len(rows),1);self.assertEqual(rows[0]["url"],"https://example.org/public")
        with self.assertRaises(radar.SourceError):radar.collect_api(src("mastodon"),"Ferrol Vello")
    def test_schema_error_not_zero(self):
        with patch.object(radar,"get_json",return_value={"error":"no"}):
            with self.assertRaises(radar.SourceError):radar.collect_api(src("gdelt"),"Ferrol")
    def test_rate_limit_stops_other_topics(self):
        with patch.object(radar,"collect_api",side_effect=radar.SourceError("HTTP 429",3600)) as api:
            with self.assertRaises(radar.SourceError):radar.collect(src("gdelt"),CFG,{})
            self.assertEqual(api.call_count,1)
    def test_cycle_error_preserves_other_sources(self):
        a,b=src("dog"),src("boe")
        def fake(s,cfg,p):
            if s["id"]=="boe":raise radar.SourceError("HTTP 429",3600)
            return [record(s)],0,{}
        with patch.object(radar,"collect",side_effect=fake):
            self.assertEqual(radar.cycle(self.path,config(a,b),now=10000),2)
        r,h,last=radar.local_search(self.path,CFG,"vivienda")
        self.assertEqual(len(r),1);states={v["id"]:v for v in h}
        self.assertEqual(states["dog"]["state"],"ok");self.assertEqual(states["boe"]["state"],"error")
        self.assertGreaterEqual(states["boe"]["next_due"],13600);self.assertTrue(last)
        with patch.object(radar,"collect") as call:
            self.assertEqual(radar.cycle(self.path,config(a,b),now=10001),0);call.assert_not_called()
    def test_valid_empty(self):
        s=src("dog")
        with patch.object(radar,"collect",return_value=([],0,{})):radar.cycle(self.path,config(s),now=10000)
        _,h,_=radar.local_search(self.path,CFG,"x");self.assertEqual(h[0]["state"],"empty")
    def test_partial_rows(self):
        s=src("dog")
        with patch.object(radar,"collect",return_value=([record(s)],2,{})):radar.cycle(self.path,config(s),now=10000)
        rows,h,_=radar.local_search(self.path,CFG,"Ferrol");self.assertEqual(h[0]["state"],"partial");self.assertEqual(len(rows),1)
    def test_304_preserves_snapshot(self):
        s=src("bbc_world")
        with patch.object(radar,"collect",return_value=([record(s)],0,{"etag":"abc"})):radar.cycle(self.path,config(s),now=10000)
        with patch.object(radar,"collect",return_value=(None,0,{"etag":"abc"})):radar.cycle(self.path,config(s),now=10000+1800)
        rows,h,_=radar.local_search(self.path,CFG,"Ferrol");self.assertEqual(len(rows),1);self.assertIn("304",h[0]["detail"]);self.assertEqual(rows[0]["seen"],11800)
    def test_cache_replaces_not_archive(self):
        s=src("bbc_world")
        with patch.object(radar,"collect",return_value=([record(s)],0,{})):radar.cycle(self.path,config(s),now=10000)
        with patch.object(radar,"collect",return_value=([],0,{})):radar.cycle(self.path,config(s),now=11800)
        rows,_,_=radar.local_search(self.path,CFG,"Ferrol");self.assertEqual(len(rows),0)
    def test_archive_survives_error_and_cache_expires(self):
        s=src("dog");b=src("bluesky")
        with patch.object(radar,"collect",side_effect=lambda s,c,p:([record(s,url="https://example.org/"+s["id"])],0,{})):radar.cycle(self.path,config(s,b),now=10000)
        with patch.object(radar,"collect",side_effect=radar.SourceError("HTTP 503")):radar.cycle(self.path,config(s,b),now=10000+86401)
        rows,_,_=radar.local_search(self.path,CFG,"Ferrol");self.assertEqual([x["source_id"] for x in rows],["dog"])
    def test_multilingual_aliases_language_and_dedupe(self):
        s=src("dog");b=src("eurostat_en")
        with radar.db(self.path) as c:
            radar.save_rows(c,s,[record(s,"Vivienda en Ferrol")],10000)
            radar.save_rows(c,b,[record(b,"Housing in Ferrol","https://example.org/b"),record(b,"Housing in Ferrol")],10000)
        rows,_,_=radar.local_search(self.path,CFG,"vivienda Ferrol")
        self.assertEqual(len(rows),2)
        rows,_,_=radar.local_search(self.path,CFG,"vivenda","en")
        self.assertEqual(len(rows),2);self.assertTrue(all(r["language"]=="en" for r in rows))
    def test_sql_injection_literal(self):
        s=src("dog")
        with radar.db(self.path) as c:radar.save_rows(c,s,[record(s)],10000)
        rows,_,_=radar.local_search(self.path,CFG,"' OR 1=1 --");self.assertEqual(rows,[])
    def test_import_preserves_original(self):
        original=self.path.parent/"history.json";original.write_text(json.dumps({"items":[{"source_id":"old","source":"Old","title":"Ferrol","url":"https://example.org/legacy","time":"2026-12-29T12:00:00Z"}]}))
        data=original.read_bytes();self.assertEqual(radar.import_history(self.path,original),1);self.assertEqual(original.read_bytes(),data)
        rows,_,_=radar.local_search(self.path,CFG,"Ferrol");self.assertEqual(rows[0]["source_id"],"legacy_old")
    def test_live_cache_rate_limit(self):
        radar.LAST_LIVE=0;radar.LIVE_CACHE.clear();cfg=config(src("gdelt"),src("bluesky"))
        with patch.object(radar,"collect_api",side_effect=lambda s,q:[record(s,q)] ) as call:
            first=radar.live_search(cfg,"Ferrol")
            second=radar.live_search(cfg,"Ferrol")
            self.assertEqual(first,second);self.assertEqual(call.call_count,2);self.assertEqual(radar.live_search(cfg,"Heilbronn")["sources"][0]["state"],"partial")
    def test_all_blocked_no_network(self):
        with patch.object(radar,"collect") as call:
            self.assertEqual(radar.cycle(self.path,config(src("x"),src("facebook")),now=10000),0);call.assert_not_called()
        _,h,_=radar.local_search(self.path,CFG,"");self.assertEqual({x["state"] for x in h},{"blocked"})
if __name__=="__main__":unittest.main()
