import copy, tempfile, time, unittest
from pathlib import Path
from unittest.mock import patch
import radar, watch_trace as wt, jetstream as js
from test_radar import src, config, record
class Trace(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/"test.sqlite"
        self.t=1767000000
    def tearDown(self):self.tmp.cleanup()
    def test_exact_words_and_hashtags(self):
        w=wt.make_watch("", "all", ["#Ferrol","vivienda"])
        self.assertTrue(wt.match(w,"#FERROL; VIVIÉNDA"))
        for bad in ["Ferrol vivienda","#Ferrolterra vivienda","#Ferrol solo","x#Ferrol vivienda"]:
            self.assertFalse(wt.match(w,bad))
        self.assertTrue(wt.match(wt.make_watch("","any",["Ferrol","Heilbronn"]),"in Heilbronn"))
        self.assertFalse(wt.match(wt.make_watch("","phrase",["Ferrol Vello"]),"Ferrol y Vello"))
    def test_first_seen_and_aggregation_dedupe(self):
        s=src("bluesky");r=record(s,"#Ferrol")
        with radar.db(self.path) as c:
            w=wt.add_watch(c,"","all",["#Ferrol"],self.t-100)
            wt.hit(c,s,[r],self.t);wt.hit(c,s,[r],self.t+4)
            x=wt.trace(c,w["id"],1,self.t+4);self.assertEqual(len(x["events"]),1)
            self.assertEqual(x["events"][0]["first_seen"],self.t)
            self.assertEqual(x["events"][0]["last_seen"],self.t+4)
            self.assertEqual(sum(b["count"] for b in x["bins"]),1)
            self.assertEqual(sum(b["count"] for b in wt.trace(c,w["id"],60,self.t+4)["bins"]),1)
            wt.cleanup(c,self.t+86401,24,30)
            x=wt.trace(c,w["id"],60,self.t+86401)
            self.assertFalse(x["events"]);self.assertEqual(x["daily_counts"][0]["count"],1)
    def test_provider_time_not_publication(self):
        s=src("gdelt");r=record(s,"Ferrol");r.update(_date_kind="provider_index",_provider_time="2025-12-29T10:00:00Z")
        with radar.db(self.path) as c:
            w=wt.add_watch(c,"","all",["Ferrol"])
            wt.hit(c,s,[r],self.t)
            x=wt.trace(c,w["id"],now=self.t)["events"][0]
            self.assertIsNone(x["publication_lag_ms"]);self.assertIsNotNone(x["provider_lag_ms"])
    def test_runs_distinguish_error_from_empty(self):
        a,b=src("dog"),src("boe")
        with patch.object(radar,"collect",side_effect=lambda s,*_: ([],0,{}) if s["id"]=="dog" else (_ for _ in ()).throw(radar.SourceError("HTTP 429"))):
            radar.cycle(self.path,config(a,b),now=self.t)
        with radar.db(self.path) as c:
            r={x["source_id"]:x for x in wt.trace(c)["runs"]}
            self.assertEqual(r["dog"]["state"],"empty");self.assertEqual(r["dog"]["count"],0)
            self.assertEqual(r["boe"]["state"],"error");self.assertIsNone(r["boe"]["count"])
    def test_stream_lineage_repost_delete_and_replay(self):
        s=src("bluesky")
        def e(did,col,key,record,op="create"):
            return {"kind":"commit","did":did,"time_us":self.t*1000000,"commit":{"collection":col,"rkey":key,"operation":op,"record":record}}
        original=e("did:plc:test1",js.POST,"p1",{"text":"#Ferrol","createdAt":"2025-12-29T10:00:00Z"})
        rep=e("did:plc:test2",js.REPOST,"r1",{"subject":{"uri":"at://did:plc:test1/app.bsky.feed.post/p1"},"createdAt":"2025-12-29T10:00:01Z"})
        with radar.db(self.path) as c:
            w=wt.add_watch(c,"","all",["#Ferrol"]);ws=wt.watches(c)
            js.process_event(c,s,rep,self.t,ws) # unknown target, no attribution
            self.assertEqual(wt.trace(c,w["id"],now=self.t)["events"],[])
            js.process_event(c,s,original,self.t,ws);js.process_event(c,s,rep,self.t+1,ws);js.process_event(c,s,rep,self.t+2,ws)
            data=wt.trace(c,w["id"],1,self.t+2);self.assertEqual(len(data["events"]),2)
            self.assertEqual(data["events"][0]["action"],"repost");self.assertEqual(data["events"][0]["actor"],"did:plc:test2")
            self.assertEqual(data["earliest_observed_originals"][0]["actor"],"did:plc:test1")
            js.process_event(c,s,e("did:plc:test2",js.REPOST,"r1",None,"delete"),self.t+3,ws)
            self.assertEqual(len(wt.trace(c,w["id"],now=self.t+3)["events"]),1)
            js.process_event(c,s,e("did:plc:test1",js.POST,"p1",None,"delete"),self.t+4,ws)
            self.assertEqual(wt.trace(c,w["id"],now=self.t+4)["events"],[])
    def test_slow_source_rotates_independently(self):
        s=src("bluesky");cfg=config(s)
        with radar.db(self.path) as c:
            for term in ["uno","dos","tres"]:wt.add_watch(c,"","all",[term])
        calls=[]
        def collect(src,cfg,prev):
            calls.extend(cfg["topics"]);return [],0,{}
        with patch.object(radar,"collect",side_effect=collect):
            radar.cycle(self.path,cfg,now=self.t)
            radar.cycle(self.path,cfg,now=self.t+3600)
        self.assertTrue({"uno","dos","tres"}<=set(calls))
    def test_invalid_watch_and_no_global_origin(self):
        with radar.db(self.path) as c:
            for m,terms in [("bad",["a"]),("phrase",["a","b"]),("all",[])]:
                with self.assertRaises(ValueError):wt.add_watch(c,"",m,terms)
            with self.assertRaises(ValueError):wt.trace(c,"invalid")
            self.assertEqual(wt.trace(c)["earliest_observed_originals"],[])
if __name__=="__main__":unittest.main()
