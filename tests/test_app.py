import base64, hashlib, json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app import LocalDatapack, MekoDatapack, MekoError, SupportFleet, fingerprint, redact

T = "Customer cannot login after password reset, session cookie rejected"

def test_second_agent_reuses_first_resolution():
    f = SupportFleet(LocalDatapack(":memory:"))
    assert f.handle(T)["source"] == "needs-resolver"
    f.resolve(T, "Clear stale session cookie.")
    hit = f.handle("Login fails customer password reset session cookie rejected", "triage-2")
    assert hit["source"] == "shared-memory" and hit["learned_by"] == "resolver-1"
    assert hit["resolution"] == "Clear stale session cookie."

def test_unrelated_ticket_misses():
    f = SupportFleet(LocalDatapack(":memory:"))
    f.resolve(T, "Clear stale session cookie.")
    assert f.handle("Printer offline floor 3 paper jam")["source"] == "needs-resolver"

def test_audit_trail_complete_and_ordered():
    f = SupportFleet(LocalDatapack(":memory:"))
    f.handle(T); f.resolve(T, "fix"); f.handle(T, "triage-2")
    assert [t["action"] for t in f.audit()] == ["miss", "learn", "reuse"]

def test_versioning_latest_wins():
    p = LocalDatapack(":memory:")
    f = SupportFleet(p)
    assert f.resolve(T, "old fix") == 1
    assert f.resolve(T, "new fix") == 2
    assert f.handle(T)["resolution"] == "new fix"

def test_malformed_rows_never_crash_recall():
    p = LocalDatapack(":memory:")
    p.db.execute("INSERT INTO memory(kind,key,value,agent,ts,version) VALUES('resolution','x','not-json','a',0,1)")
    p.db.execute("INSERT INTO memory(kind,key,value,agent,ts,version) VALUES('resolution','y',?,'a',0,1)",
                 (json.dumps({"nsit": 1, "kind": "resolution", "key": "y", "value": {"nope": 1}}),))
    p.db.commit()
    assert p.recall_similar("resolution", T) is None
    assert p.recall("resolution", "y") is None

def test_secrets_and_emails_redacted_before_storage():
    assert "hunter2" not in redact("password=hunter2 mail me a@b.com Bearer abc123")
    p = LocalDatapack(":memory:"); f = SupportFleet(p)
    f.resolve("login broken for a@b.com password=hunter2", "reset token=xyzsecret now")
    stored = " ".join(r[0] for r in p.db.execute("SELECT value FROM memory"))
    assert "hunter2" not in stored and "a@b.com" not in stored and "xyzsecret" not in stored

def test_short_technical_keywords_kept():
    f = SupportFleet(LocalDatapack(":memory:"))
    f.resolve("API returns 500 from DB pool", "Raise DB pool size.")
    assert f.handle("DB pool API 500 errors")["source"] == "shared-memory"

class FakeMeko:
    """In-memory stand-in speaking the official Meko tool names/shapes."""
    def __init__(self): self.memories = []; self.calls = []
    def __call__(self, url, body, headers):
        self.calls.append((body["method"], body.get("params", {}), headers))
        if body["method"] == "initialize":
            return {"jsonrpc": "2.0", "id": body["id"], "result": {"protocolVersion": "2025-03-26"}}, {"Mcp-Session-Id": "s1"}
        name, args = body["params"]["name"], body["params"]["arguments"]
        if name == "memory_add":
            self.memories.append(args["text"]); result = {"content": [{"type": "text", "text": "stored"}]}
        elif name == "memory_search":
            hits = [{"memory": m, "score": 0.9} for m in self.memories]
            result = {"structuredContent": {"results": hits}}
        elif name == "memory_get_all":
            result = {"structuredContent": {"memories": [{"memory": m} for m in self.memories]}}
        else:
            return {"jsonrpc": "2.0", "id": body["id"], "error": {"code": -32601, "message": f"unknown tool {name}"}}, {}
        return {"jsonrpc": "2.0", "id": body["id"], "result": result}, {}

def test_meko_adapter_official_tools_and_normalized_shape():
    fake = FakeMeko()
    pack = MekoDatapack(api_key="mko_tkn_test", datapack_id="dp-1", transport=fake)
    f = SupportFleet(pack)
    assert f.handle(T)["source"] == "needs-resolver"
    assert f.resolve(T, "Clear stale session cookie.") == 1
    hit = f.handle("Login fails customer password reset session cookie rejected", "triage-2")
    assert hit == {"source": "shared-memory", "resolution": "Clear stale session cookie.",
                   "learned_by": "resolver-1"}
    assert [t["action"] for t in f.audit()] == ["miss", "learn", "reuse"]
    tools = [p["name"] for m, p, h in fake.calls if m == "tools/call"]
    assert set(tools) <= {"memory_add", "memory_search", "memory_get_all", "conversation_create", "conversation_add_message", "knowledgebase_search"}
    assert all(p["arguments"].get("datapack_id") == "dp-1" for m, p, h in fake.calls if m == "tools/call")
    assert all(h.get("Authorization") == "Bearer mko_tkn_test" and h.get("User-Agent") for m, p, h in fake.calls)
    ids = [i for i, (m, p, h) in enumerate(fake.calls)]
    assert fake.calls[0][0] == "initialize" and len(ids) == len(set(ids))

def test_meko_error_is_loud_not_silent():
    def boom(url, body, headers):
        if body["method"] == "initialize":
            return {"result": {}}, {}
        return {"error": {"code": -32000, "message": "free_tier_limit_reached"}}, {}
    pack = MekoDatapack(api_key="k", transport=boom)
    try:
        pack.recall_similar("resolution", T); assert False, "must raise"
    except MekoError as e:
        assert "free_tier_limit_reached" in str(e)

def test_knowledge_base_answers_first_time_ticket():
    p = LocalDatapack(":memory:"); f = SupportFleet(p)
    p.seed_knowledge("runbook", "Session cookie rejected after password reset: clear stale cookie, reissue SameSite=Lax.")
    hit = f.handle("session cookie rejected password reset login", "triage-9")
    assert hit["source"] == "knowledge-base" and "SameSite" in hit["resolution"]

def test_conversation_capture_feedback_and_learning():
    f = SupportFleet(LocalDatapack(":memory:"))
    f.handle(T); f.resolve(T, "Clear stale session cookie.")
    assert f.handle(T, "triage-2")["source"] == "shared-memory"
    f.feedback(T, True)
    acts = [t["action"] for t in f.audit()]
    assert acts == ["miss", "learn", "reuse", "feedback-ok"]
    learn = f.learning()
    assert learn["answered_from_context"] == 1 and learn["reuse_rate"] > 0
    ctx = f.context("login password reset session cookie")
    assert ctx["memory"] and ctx["conversation"]

def test_artifact_report_roundtrip_hash():
    f = SupportFleet(LocalDatapack(":memory:"))
    out = f.publish_report("# report\n12/12 recalled")
    assert len(out["content_hash"]) == 64 and out["filename"].endswith(".md")

def test_meko_full_context_surface_tools():
    class FullFake(FakeMeko):
        def __call__(self, url, body, headers):
            if body["method"] == "tools/call" and body["params"]["name"] not in (
                    "memory_add", "memory_search", "memory_get_all"):
                self.calls.append((body["method"], body.get("params", {}), headers))
                name = body["params"]["name"]
                digest = hashlib.sha256(base64.b64decode(
                    body["params"]["arguments"].get("content_base64", ""))).hexdigest()
                payload = {"conversation_id": "c1", "content_hash": digest,
                           "memory": [], "knowledge_base": [], "conversation": []}
                return {"jsonrpc": "2.0", "id": body["id"],
                        "result": {"structuredContent": payload}}, {}
            return super().__call__(url, body, headers)
    fake = FullFake()
    f = SupportFleet(MekoDatapack(api_key="test-key", datapack_id="dp-1", transport=fake))
    f.resolve(T, "Clear stale session cookie.")
    assert f.handle(T, "triage-2")["source"] == "shared-memory"
    rep = f.publish_report("# r")
    assert rep["content_hash"] == hashlib.sha256(b"# r").hexdigest() and rep["hash_verified"]
    assert f.context("login")["memory"] == []
    f.learning()
    tools = [p["name"] for m, p, h in fake.calls if m == "tools/call"]
    for expected in ("conversation_create", "conversation_add_message", "artifact_put",
                     "context_search", "selflearning_status"):
        assert expected in tools, tools
    assert f.context_errors == []


def test_meko_traces_page_through_all_pages():
    class Paged(FakeMeko):
        def __call__(self, url, body, headers):
            if body["method"] == "tools/call" and body["params"]["name"] == "memory_get_all":
                page = body["params"]["arguments"]["page"]
                rows = [{"memory": m} for m in self.memories[(page-1)*2:page*2]]
                result = {"structuredContent": {"memories": rows, "total": len(self.memories),
                                                "page": page, "page_size": 2,
                                                "total_pages": (len(self.memories)+1)//2}}
                return {"jsonrpc": "2.0", "id": body["id"], "result": result}, {}
            return super().__call__(url, body, headers)
    f = SupportFleet(MekoDatapack(api_key="<redacted>", datapack_id="dp-1", transport=Paged()))
    f.handle(T); f.resolve(T, "fix"); f.handle(T, "triage-2"); f.feedback(T, True)
    assert [t["action"] for t in f.audit()] == ["miss", "learn", "reuse", "feedback-ok"]

def test_meko_error_shaped_search_is_failure_not_empty():
    def err(url, body, headers):
        if body["method"] == "initialize":
            return {"result": {}}, {}
        return {"result": {"structuredContent": {"error": "free_tier_limit_reached"}}}, {}
    pack = MekoDatapack(api_key="<redacted>", transport=err)
    try:
        pack.recall_similar("resolution", T); assert False, "must raise, not miss"
    except MekoError as e:
        assert "free_tier_limit_reached" in str(e)

def test_meko_artifact_hash_mismatch_is_loud():
    def bad(url, body, headers):
        if body["method"] == "initialize":
            return {"result": {}}, {}
        return {"result": {"structuredContent": {"content_hash": "ab" * 32}}}, {}
    pack = MekoDatapack(api_key="<redacted>", transport=bad)
    try:
        pack.artifact_put("r.md", "# r"); assert False, "must raise"
    except MekoError as e:
        assert "hash mismatch" in str(e)
