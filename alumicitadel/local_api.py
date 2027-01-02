"""Experimental loopback JSON API for a trusted managed runtime.

No provisioning endpoints, remote bind, CORS, arbitrary commands, or automatic
execution from model output. This transport is not a production security boundary.
"""
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from importlib.resources import files

_MAX_BODY = 65536

def _string(value):
    return isinstance(value, str) and bool(value.strip())

def _owner(value):
    return value is None or _string(value)

def _integer(value):
    return type(value) is int

def create_server(runtime, port=0):
    """Bind IPv4 loopback only. Trusted host must issue sessions separately."""
    if runtime.executor is None:
        raise ValueError("Managed execution is required")
    if type(port) is not int or not 0 <= port <= 65535:
        raise ValueError("Invalid port")
    operations = {
        "/performance/summary": ({},lambda t,d: runtime.performance.summary(t)),
        "/performance/read": ({"task_id":_string},lambda t,d: runtime.performance.read(t,**d)),
        "/performance/review": ({"task_id":_string,"expected_head":_owner,"scores":lambda x:x is None or isinstance(x,dict),"note":_string},lambda t,d: runtime.performance.review(t,**d)),
        "/performance/compare": ({"first_task_id":_string,"second_task_id":_string},lambda t,d: runtime.performance.compare(t,**d)),
        "/learning/use/suggest": ({"task_id":_string},lambda t,d: runtime.learning_use.suggest(t,**d)),
        "/learning/use/request": ({"task_id":_string,"references":lambda x:isinstance(x,list)},lambda t,d: runtime.learning_use.request(t,**d)),
        "/learning/use/read": ({"task_id":_string},lambda t,d: runtime.learning_use.read(t,**d)),
        "/learning/use/review": ({"task_id":_string,"expected_head":_string,"decision":_string,"note":_string},lambda t,d: runtime.learning_use.review(t,**d)),
        "/learning/use/feedback": ({"task_id":_string,"packet_id":_string,"outcome":_string,"issue":_string,"note":_string},lambda t,d: runtime.learning_use.feedback(t,**d)),
        "/learning/use/summary": ({},lambda t,d: runtime.learning_use.summary(t)),
        "/tasks/run-with-learning": ({"task_id":_string,"packet_id":_string},lambda t,d: {"result":runtime.executor.run_with_learning(t,**d)}),
        "/learning/propose": ({"task_id":_string,"kind":_string,"scope":_string,"title":_string,"content":_string,
                                 "rationale":_string,"limitations":lambda x:isinstance(x,list)},lambda t,d: runtime.learning.propose(t,**d)),
        "/learning/proposals": ({"limit":_integer,"before":lambda x:x is None or _integer(x)},lambda t,d: runtime.learning.proposals(t,**d)),
        "/learning/read": ({"proposal_id":_string},lambda t,d: runtime.learning.read(t,**d)),
        "/learning/journal": ({"limit":_integer,"before":lambda x:x is None or _integer(x)},lambda t,d: runtime.learning.journal(t,**d)),
        "/learning/review": ({"proposal_id":_string,"expected_head":_string,"decision":_string,"note":_string,
                               "evidence_id":_owner,"evidence_head":_owner},lambda t,d: runtime.learning.review(t,**d)),
        "/evidence/list": ({"limit":_integer,"before":lambda x:x is None or _integer(x)},lambda t,d: runtime.evidence_ledger.list(t,**d)),
        "/evidence/register": ({"task_id":_string},lambda t,d: runtime.evidence_ledger.register(t,**d)),
        "/evidence/read": ({"record_id":_string},lambda t,d: runtime.evidence_ledger.read(t,**d)),
        "/evidence/review": ({"record_id":_string,"expected_head":_string,"decision":_string,"note":_string,
                              "open_questions":lambda x:isinstance(x,list)},lambda t,d: runtime.evidence_ledger.review(t,**d)),
        "/skills/catalog": ({},lambda t,d: runtime.skill_catalog(t)),
        "/session": ({},lambda t,d: runtime.gateway.describe_session(t)),
        "/organization/presets": ({},lambda t,d: runtime.organization_presets(t)),
        "/organization/draft": ({},lambda t,d: runtime.read_draft(t)),
        "/organization/draft/save": ({"revision":_integer,"organization":lambda x:isinstance(x,dict)},lambda t,d: runtime.save_draft(t,**d)),
        "/organization/profile/preview": ({"revision":_integer,"settings":lambda x:isinstance(x,dict)},lambda t,d: runtime.preview_profile(t,**d)),
        "/organization/list": ({},lambda t,d: runtime.gateway.organization_summary(t)),
        "/monitor/samples": ({},lambda t,d: runtime.resource_history(t)),
        "/monitor/status": ({},lambda t,d: runtime.monitor_status(t)),
        "/history/list": ({},lambda t,d: runtime.operational_history(t)),
        "/history/compare": ({"first_task_id":_string,"second_task_id":_string},lambda t,d: runtime.compare_completed_tasks(t,**d)),
        "/routing/status": ({},lambda t,d: runtime.routing_status(t)),
        "/history/task": ({"task_id":_string},lambda t,d: runtime.task_trace(t,**d)),
        "/budget/status": ({},lambda t,d: runtime.budget_status(t)),
        "/plans/options": ({},lambda t,d: runtime.planning.options(t)),
        "/plans/list": ({},lambda t,d: runtime.planning.list(t)),
        "/plans/read": ({"plan_id":_string},lambda t,d: runtime.planning.read(t,**d)),
        "/plans/create": ({"objective":_string,"steps":lambda x:isinstance(x,list)},lambda t,d: runtime.planning.create(t,**d)),
        "/plans/request": ({"objective":_string,"planner":_string,"choices":lambda x:isinstance(x,list)},lambda t,d: runtime.planning.request(t,**d)),
        "/plans/import": ({"plan_id":_string},lambda t,d: runtime.planning.import_proposal(t,**d)),
        "/plans/discard": ({"plan_id":_string},lambda t,d: runtime.planning.discard(t,**d)),
        "/plans/review": ({"plan_id":_string,"action":_string},lambda t,d: runtime.planning.review(t,**d)),
        "/plans/submit-step": ({"plan_id":_string,"step_id":_string},lambda t,d: runtime.planning.submit_step(t,**d)),
        "/tasks/submit": ({"recipient":_string,"permission":_string,"description":_string},
                          lambda t,d: asdict(runtime.gateway.submit(t,**d))),
        "/tasks/delegate": ({"recipient":_string,"permission":_string,"description":_string,"parent_id":_string},
                            lambda t,d: asdict(runtime.gateway.submit(t,**d))),
        "/tasks/approve": ({"task_id":_string},
                           lambda t,d: asdict(runtime.gateway.transition(t,d["task_id"],"approve"))),
        "/tasks/reject": ({"task_id":_string},
                          lambda t,d: asdict(runtime.gateway.transition(t,d["task_id"],"reject"))),
        "/tasks/read": ({"task_id":_string},lambda t,d: asdict(runtime.gateway.get(t,**d))),
        "/tasks/list": ({},lambda t,d: runtime.gateway.list_tasks(t)),
        "/tasks/running": ({},lambda t,d: runtime.gateway.list_running(t)),
        "/tasks/recover": ({"task_id":_string},lambda t,d: asdict(runtime.executor.recover(t,**d))),
        "/tasks/run": ({"task_id":_string},lambda t,d: {"result":runtime.executor.run(t,**d)}),
        "/mail/send": ({"recipient":_string,"body":_string},lambda t,d: {"id":runtime.mail.send(t,**d)}),
        "/mail/peek": ({},lambda t,d: [asdict(x) for x in runtime.mail.peek(t)]),
        "/mail/ack": ({"delivery_id":_integer},lambda t,d: runtime.mail.acknowledge(t,**d)),
        "/memory/search": ({"query":_string,"limit":_integer},lambda t,d: runtime.memory.search(t,**d)),
        "/memory/search/semantic": ({"query":_string,"limit":_integer,"mode":_string},lambda t,d: runtime.semantic_search(t,**d)),
        "/memory/read": ({},lambda t,d: runtime.memory.read(t)),
        "/memory/write": ({"owner":_owner,"body":_string},lambda t,d: runtime.memory.write(t,**d)),
    }

    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            self.request.settimeout(5)
            super().setup()

        def log_message(self, format, *args):
            # No request paths, tokens, or payloads in default logs.
            pass

        def _reply(self, status, payload):
            data = json.dumps(payload,ensure_ascii=True).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type","application/json; charset=utf-8")
            self.send_header("Cache-Control","no-store")
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("Referrer-Policy","no-referrer")
            self.send_header("X-Frame-Options","DENY")
            self.send_header("Cross-Origin-Resource-Policy","same-origin")
            self.send_header("Content-Security-Policy","default-src 'none'; frame-ancestors 'none'")
            self.send_header("Connection","close")
            self.close_connection=True
            self.send_header("Content-Length",str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _local(self):
            expected = "127.0.0.1:" + str(self.server.server_port)
            origin = self.headers.get_all("Origin",[])
            return self.headers.get_all("Host") == [expected] and origin in ([],["http://"+expected])

        def do_GET(self):
            if not self._local():
                return self._reply(403,{"error":"denied"})
            if self.path == "/health":
                return self._reply(200,{"status":"ok"})
            assets = {"/":("index.html","text/html; charset=utf-8"),
                      "/dashboard.css":("dashboard.css","text/css; charset=utf-8"),
                      "/dashboard.js":("dashboard.js","text/javascript; charset=utf-8")}
            # Ignore bounded query strings on the public dashboard entry only.
            # Asset and authenticated API routes retain exact path matching.
            path = "/" if self.path.startswith("/?") and len(self.path) <= 2048 else self.path
            asset = assets.get(path)
            if asset is None:
                return self._reply(404,{"error":"not found"})
            name, content_type = asset
            raw = files("alumicitadel").joinpath("web", name).read_bytes()
            self.send_response(200)
            self.send_header("Content-Type",content_type)
            self.send_header("Content-Length",str(len(raw)))
            self.send_header("Cache-Control","no-store")
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("Referrer-Policy","no-referrer")
            self.send_header("X-Frame-Options","DENY")
            self.send_header("Cross-Origin-Resource-Policy","same-origin")
            self.send_header("Content-Security-Policy","default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
            self.end_headers()
            self.wfile.write(raw)

        def do_POST(self):
            if not self._local():
                return self._reply(403,{"error":"denied"})
            route = operations.get(self.path)
            if route is None:
                return self._reply(404,{"error":"not found"})
            auth = self.headers.get_all("Authorization",[])
            if len(auth)!=1 or not auth[0].startswith("Bearer ") or not 1<=len(auth[0][7:])<=128:
                return self._reply(403,{"error":"denied"})
            if self.headers.get_all("Content-Type") != ["application/json"] or self.headers.get("Transfer-Encoding") is not None:
                return self._reply(400,{"error":"invalid request"})
            lengths = self.headers.get_all("Content-Length",[])
            if len(lengths)!=1 or not lengths[0].isascii() or not lengths[0].isdigit() or len(lengths[0])>6:
                return self._reply(400,{"error":"invalid request"})
            length = int(lengths[0])
            if not 1<=length<=_MAX_BODY:
                return self._reply(413,{"error":"invalid size"})
            try:
                raw = self.rfile.read(length)
                if len(raw)!=length:
                    raise ValueError("Incomplete request")
                def unique(pairs):
                    result = dict(pairs)
                    if len(result)!=len(pairs):
                        raise ValueError("Duplicate key")
                    return result
                def invalid_constant(_):
                    raise ValueError("Non-finite JSON number")
                data = json.loads(raw.decode("utf-8"),object_pairs_hook=unique,parse_constant=invalid_constant)
                # Reject escaped lone surrogates and overflowed floats before any
                # authenticated mutation or database encoding occurs.
                json.dumps(data,ensure_ascii=False,allow_nan=False).encode("utf-8")
                schema, operation = route
                if not isinstance(data,dict) or set(data)!=set(schema) or any(not check(data[k]) for k,check in schema.items()):
                    raise ValueError("Invalid fields")
                result = operation(auth[0][7:],data)
            except PermissionError:
                return self._reply(403,{"error":"denied"})
            except (ValueError,TypeError,RecursionError,TimeoutError):
                return self._reply(400,{"error":"invalid request"})
            except RuntimeError:
                return self._reply(409,{"error":"operation unavailable"})
            except Exception:
                return self._reply(500,{"error":"operation failed"})
            self._reply(200,{"data":result})

    class PrivateHTTPServer(HTTPServer):
        def handle_error(self,request,client_address):
            # Raw socket/handler tracebacks can expose implementation details.
            # The local operator may use the structured diagnostics instead.
            pass

    return PrivateHTTPServer(("127.0.0.1",port),Handler)
