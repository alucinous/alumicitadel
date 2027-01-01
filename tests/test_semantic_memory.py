import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from alumicitadel.core import Agent, Organization
from alumicitadel.host import build_host
from alumicitadel.profile import make_profile
from alumicitadel.semantic import OllamaEmbedder, unit_vectors, preview
from alumicitadel.local_api import create_server
from threading import Thread
import urllib.request
import urllib.error

RULES = {"memory.read","memory.semantic"}
TAG = "bge-m3:567m"


def organization():
    return Organization([Agent("lead","Lead",permissions=RULES),
                         Agent("worker","Worker","lead",RULES),
                         Agent("other","Other","lead",{"memory.read"})])


def settings(**changes):
    return {"backend":"ollama","default_model":"qwen2.5:3b","docker_image":None,
            "budget":65536,"agent_limits":{"worker":32768},"model_overrides":{},
            "task_model_overrides":{},"local_resource_policy":{"min_available_ram_mib":256},
            "semantic_memory":{"embedding_model":TAG},**changes}


class FakeEmbedder:
    model=TAG
    def __init__(self): self.calls=[]; self.actual=17; self.failure=False
    def embed(self,texts):
        self.calls.append(texts)
        if self.failure: raise ValueError("SENSITIVE DAEMON BODY")
        return [[1,0]]+[[1,0] if "eletricidade" in s else [0,1] for s in texts[1:]],self.actual


class SemanticTests(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory();self.addCleanup(d.cleanup);self.root=Path(d.name)
        self.org=organization()
        self.r=build_host(self.root/"db",organization=self.org,profile=make_profile(self.org,settings()))
        self.r._semantic.embedder=self.embedder=FakeEmbedder()
        self.h=self.r.provisioner.issue_human("reviewer");self.w=self.r.provisioner.issue_agent("worker")
        self.o=self.r.provisioner.issue_agent("other");self.l=self.r.provisioner.issue_agent("lead")
        self.ram=patch("alumicitadel.router.memory_snapshot",return_value={"status":"ok","available_bytes":8*1024**3})
        self.ram.start();self.addCleanup(self.ram.stop)

    def seed(self):
        self.r.memory.write(self.h,None,"Economia de eletricidade: desligar aparelhos.")
        self.r.memory.write(self.h,"worker","Receita de bolo de chocolate.")
        self.r.memory.write(self.h,"other","PRIVATE-other eletricidade")

    def test_scope_synonyms_usage_no_mutation(self):
        self.seed();before=self.r.memory.read(self.w)
        result=self.r.semantic_search(self.w,"Reduzir consumo energético",5,"semantic")
        self.assertEqual(result["results"][0]["owner"],None)
        self.assertEqual(result["results"][0]["semantic_score"],1)
        self.assertEqual(result["accounted_tokens"],17)
        self.assertNotIn("PRIVATE-other",str(self.embedder.calls))
        self.assertEqual(self.r.memory.read(self.w),before)
        self.assertFalse(result["automatic_context_injection"])
        self.assertTrue(result["requires_human_review"])
        self.assertEqual(self.r.budget.remaining,65536-17)
        self.assertIn("embedding:"+TAG,str(self.r.budget.summary()))
        self.assertEqual(self.r.memory.search(self.w,"energético")["results"],[])

    def test_hybrid_and_recent_candidate_limit(self):
        self.seed()
        for i in range(20):self.r.memory.write(self.h,"worker",f"Registro {i} de eletricidade "+ "á"*900)
        for i in range(20):self.r.memory.write(self.h,"other","PRIVATE-other")
        result=self.r.semantic_search(self.w,"eletricidade",10,"hybrid")
        self.assertEqual(result["candidate_count"],12)
        self.assertEqual(len(self.embedder.calls[0]),13)
        self.assertTrue(all(len(s.encode())<=768 for s in self.embedder.calls[0][1:]))
        self.assertTrue(all(item["truncated"] for item in result["results"]))
        self.assertNotIn("PRIVATE-other",str(self.embedder.calls))
        self.assertEqual(result["mode"],"hybrid")
        self.assertEqual(len(result["results"]),10)

    def test_hybrid_does_not_bury_strong_synonym_match(self):
        self.r.memory.write(self.h,None,"eletricidade")
        for i in range(5):
            self.r.memory.write(self.h,"worker","Reduzir consumo energético " + str(i))
        result=self.r.semantic_search(self.w,"Reduzir consumo energético",3,"hybrid")
        self.assertEqual(result["results"][0]["text"],"eletricidade")
        self.assertAlmostEqual(result["results"][0]["score"],.85)

    def test_hybrid_lexical_signal_breaks_dense_tie(self):
        self.r.memory.write(self.h,None,"eletricidade iluminação")
        self.r.memory.write(self.h,None,"eletricidade aparelhos")
        result=self.r.semantic_search(self.w,"iluminação",2,"hybrid")
        self.assertEqual(result["results"][0]["text"],"eletricidade iluminação")
        self.assertEqual(result["results"][0]["semantic_score"],1)

    def test_denied_before_embeddings(self):
        self.seed()
        for token in (self.o,self.l,self.h,"invalid"):
            with self.assertRaises(PermissionError):
                self.r.semantic_search(token,"energia",5,"semantic")
        self.assertEqual(self.embedder.calls,[])
        self.assertEqual(self.r.budget.remaining,65536)

    def test_empty_invalid_and_busy(self):
        self.assertEqual(self.r.semantic_search(self.w,"energia",5,"semantic")["results"],[])
        self.seed()
        for query,limit,mode in (("",5,"semantic"),("x"*513,5,"semantic"),("energia",True,"semantic"),("energia",11,"semantic"),("energia",5,"bad")):
            with self.assertRaises(ValueError):self.r.semantic_search(self.w,query,limit,mode)
        with self.r._router.local_model_slot():
            with self.assertRaises(RuntimeError):self.r.semantic_search(self.w,"energia",5,"semantic")
        self.assertEqual(self.embedder.calls,[])
        self.assertEqual(self.r.budget.remaining,65536)

    def test_low_ram_and_budget_refuse_before_network(self):
        self.seed()
        with patch("alumicitadel.router.memory_snapshot",return_value={"status":"unavailable"}):
            with self.assertRaises(RuntimeError):self.r.semantic_search(self.w,"energia",5,"semantic")
        self.r.budget.reserve("worker","fixture",32768)
        with self.assertRaises(RuntimeError):self.r.semantic_search(self.w,"energia",5,"semantic")
        self.assertEqual(self.embedder.calls,[])

    def test_failure_retains_estimate_and_no_retry(self):
        self.seed();self.embedder.failure=True
        with self.assertRaisesRegex(RuntimeError,"no automatic retry") as ctx:
            self.r.semantic_search(self.w,"energia",5,"semantic")
        self.assertNotIn("SENSITIVE",str(ctx.exception))
        self.assertEqual(len(self.embedder.calls),1)
        self.assertLess(self.r.budget.remaining,65536)
        self.assertEqual(self.r.budget.recovery_status()["open_reservations"],0)

    def test_unknown_tokens_conservative(self):
        self.seed();self.embedder.actual=None
        result=self.r.semantic_search(self.w,"energia",5,"semantic")
        self.assertGreater(result["accounted_tokens"],0)
        self.assertIsNone(result["reported_tokens"])
        self.assertEqual(65536-self.r.budget.remaining,result["accounted_tokens"])

    def test_http_session_grants_and_exact_fields(self):
        self.seed()
        with create_server(self.r) as server:
            th=Thread(target=server.serve_forever,daemon=True); th.start()
            def post(path,token,body):
                req=urllib.request.Request(f"http://127.0.0.1:{server.server_port}"+path,
                     data=json.dumps(body).encode(),headers={"Content-Type":"application/json","Authorization":"Bearer "+token})
                with urllib.request.urlopen(req,timeout=5) as res:return json.load(res)["data"]
            payload={"query":"energia","limit":5,"mode":"semantic"}
            try:
                self.assertIn("memory.semantic",post("/session",self.w,{})["operations"])
                self.assertNotIn("memory.semantic",post("/session",self.o,{})["operations"])
                self.assertEqual(post("/memory/search/semantic",self.w,payload)["mode"],"semantic")
                for token,body,status in ((self.o,payload,403),(self.w,{**payload,"owner":"other"},400)):
                    with self.assertRaises(urllib.error.HTTPError) as ctx:post("/memory/search/semantic",token,body)
                    self.assertEqual(ctx.exception.code,status)
            finally:
                server.shutdown();th.join(5)

    def test_profile_opt_in_and_binding(self):
        self.assertEqual(make_profile(self.org,settings())["schema"],3)
        without=settings();without.pop("semantic_memory")
        v2=make_profile(self.org,without);self.assertEqual(v2["schema"],2)
        r=build_host(self.root/"old",organization=self.org,profile=v2)
        with self.assertRaises(PermissionError):
            r.semantic_search(r.provisioner.issue_agent("worker"),"energia",5,"semantic")
        with self.assertRaises(ValueError):build_host(self.root/"db",organization=self.org,profile=v2)
        for value in ({"embedding_model":"x:cloud"},{"embedding_model":"x:q-cloud"},{"embedding_model":"untagged"},{"embedding_model":TAG,"url":"https://example.com"},None):
            with self.assertRaises(ValueError):make_profile(self.org,settings(semantic_memory=value))
        with self.assertRaises(ValueError):
            make_profile(Organization([Agent("lead","L"),Agent("worker","W","lead",{"memory.read"})]),settings())


class EmbeddingTests(unittest.TestCase):
    def test_vectors_reject_invalid_geometry(self):
        for vec in ([],[[0,0]],[[True,1]],[[float("nan"),1]],[[float("inf"),1]],[[1,2],[1]],[[10**1000]],[[1]*4097]):
            with self.subTest(size=len(vec)):
                with self.assertRaises(ValueError):unit_vectors(vec,1 if len(vec)!=2 else 2)
        self.assertEqual(unit_vectors([[3,4]],1),[[.6,.8]])
        self.assertLessEqual(len(preview("á"*900).encode()),768)

    def test_adapter_exact_inventory_and_body(self):
        model=OllamaEmbedder(TAG)
        valid={"model":TAG,"embeddings":[[3,4],[4,3]],"prompt_eval_count":12}
        inventory={"models":[{"name":TAG,"model":TAG}]}
        with patch.object(model,"_request",side_effect=[inventory,valid]) as request:
            vectors,count=model.embed(["query","document"])
        self.assertEqual(count,12);self.assertEqual(len(vectors),2)
        self.assertEqual(request.call_args_list[0].args,("/api/tags",))
        path,body=request.call_args_list[1].args
        self.assertEqual(path,"/api/embed")
        self.assertEqual(json.loads(body),{"model":TAG,"input":["query","document"],"truncate":False,"keep_alive":0,"options":{"num_ctx":2048}})

    def test_remote_ambiguous_wrong_model_and_malformed_response(self):
        model=OllamaEmbedder(TAG)
        for rows in ([],[{"name":TAG,"remote_host":"https://example.com"}],[{"name":TAG},{"name":TAG}]):
            with patch.object(model,"_request",return_value={"models":rows}) as request:
                with self.assertRaises(RuntimeError):model.embed(["query"])
                self.assertEqual(request.call_count,1)
        for bad in ({"model":"other","embeddings":[[1]]},{"model":TAG,"embeddings":[[0]]},{"model":TAG,"embeddings":[[1],[1]]}):
            with patch.object(model,"_request",side_effect=[{"models":[{"name":TAG}]},bad]):
                with self.assertRaises(ValueError):model.embed(["query"])
        with self.assertRaises(ValueError):model.embed(["x"*2049])
