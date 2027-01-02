"""Never Solve It Twice — multi-agent support with one shared, governed memory.

ContextCon (Yugabyte/Meko) submission. Three agents (triage, resolver,
auditor) share ONE datapack: a resolution learned by any agent is recalled
by every other agent, and every decision leaves a trace.

Memory layer (same interface, two implementations):
- MekoDatapack: Meko Cloud MCP endpoint https://mcp.mekodata.ai/mcp using
  the official tools memory_add / memory_search / memory_get_all
  (docs.mekodata.ai/reference/mcp-server). Set MEKO_API_KEY and
  MEKO_DATAPACK_ID. Payloads are stored as JSON text so recall returns the
  exact normalized shape the local pack returns.
- LocalDatapack: SQLite, zero setup, so demo/tests run anywhere offline.
  It is a fallback for development, NOT a substitute for Meko in judging.
"""
import base64, hashlib, itertools, json, os, re, sqlite3, threading, time, urllib.error, urllib.request

MEKO_MCP_URL = "https://mcp.mekodata.ai/mcp"
_STOP = set("the a an and or to of in on for with is are was were be been it this that "
            "customer user please help cannot cant can't wont won't after before when".split())
_SECRET = re.compile(r"(?i)(bearer\s+\S+|mko_tkn_\S+|sk-[A-Za-z0-9_-]{8,}|"
                     r"(?:password|passwd|secret|token|api[_-]?key)\s*[:=]\s*\S+|"
                     r"[\w.+-]+@[\w-]+\.[\w.]+)")

def redact(text):
    """Governance: never store credentials or emails in shared memory."""
    return _SECRET.sub("[REDACTED]", str(text))

def keywords(text):
    return {w for w in re.findall(r"[a-z0-9]+", str(text).lower())
            if len(w) >= 2 and w not in _STOP}

def fingerprint(text):
    return hashlib.sha256(" ".join(sorted(keywords(text))).encode()).hexdigest()[:16]

def _payload(kind, key, value, agent):
    return {"nsit": 1, "kind": kind, "key": key, "value": value, "agent": agent,
            "ts": time.time()}

def _hit(payload, score=None):
    """Normalize any stored payload to the one hit shape callers rely on."""
    if not isinstance(payload, dict) or payload.get("nsit") != 1:
        return None
    value = payload.get("value")
    resolution = value.get("resolution") if isinstance(value, dict) else value
    if not isinstance(resolution, str) or not resolution:
        return None
    hit = {"value": resolution, "learned_by": payload.get("agent", "unknown"),
           "version": payload.get("version", 1)}
    if score is not None:
        hit["score"] = round(score, 2)
    return hit

class LocalDatapack:
    """Shared memory + decision traces (SQLite implementation)."""
    def __init__(self, path="datapack.db"):
        self._lock = threading.Lock()
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS memory(id INTEGER PRIMARY KEY, kind TEXT, key TEXT, value TEXT, agent TEXT, ts REAL, version INTEGER);
        CREATE TABLE IF NOT EXISTS traces(id INTEGER PRIMARY KEY, agent TEXT, action TEXT, detail TEXT, ts REAL);
        CREATE INDEX IF NOT EXISTS idx_memory_kind_key ON memory(kind, key, version);
        CREATE TABLE IF NOT EXISTS conversations(id INTEGER PRIMARY KEY, session TEXT, agent TEXT, input TEXT, output TEXT, ts REAL);
        CREATE TABLE IF NOT EXISTS knowledge(id INTEGER PRIMARY KEY, title TEXT, body TEXT, agent TEXT, ts REAL);
        CREATE TABLE IF NOT EXISTS artifacts(hash TEXT PRIMARY KEY, filename TEXT, body TEXT, agent TEXT, ts REAL);
        """)
    def remember(self, kind, key, value, agent):
        with self._lock:
            v = self.db.execute("SELECT COALESCE(MAX(version),0)+1 FROM memory WHERE kind=? AND key=?",
                                (kind, key)).fetchone()[0]
            payload = _payload(kind, key, value, agent); payload["version"] = v
            self.db.execute("INSERT INTO memory(kind,key,value,agent,ts,version) VALUES(?,?,?,?,?,?)",
                            (kind, key, json.dumps(payload), agent, time.time(), v))
            self.db.commit(); return v
    def _latest(self, kind):
        rows = self.db.execute(
            "SELECT m.value FROM memory m WHERE m.kind=? AND m.version=("
            " SELECT MAX(version) FROM memory WHERE kind=m.kind AND key=m.key)", (kind,))
        for (raw,) in rows:
            try:
                yield json.loads(raw)
            except (ValueError, TypeError):
                continue  # malformed row: skip, never crash recall
    def recall(self, kind, key):
        for payload in self._latest(kind):
            if isinstance(payload, dict) and payload.get("key") == key:
                return _hit(payload)
        return None
    def recall_similar(self, kind, text, threshold=0.45):
        """Keyword-overlap recall: same bug, different wording still hits."""
        words = keywords(text)
        if not words:
            return None
        best = None
        for payload in self._latest(kind):
            hit = _hit(payload)
            if not hit:
                continue
            stored = set(payload["value"].get("_kw", [])) if isinstance(payload.get("value"), dict) else set()
            if not stored:
                continue
            score = len(words & stored) / len(words | stored)
            if score >= threshold and (best is None or score > best[0]):
                best = (score, _hit(payload, score))
        return best[1] if best else None
    def trace(self, agent, action, detail):
        with self._lock:
            self.db.execute("INSERT INTO traces(agent,action,detail,ts) VALUES(?,?,?,?)",
                            (agent, action, redact(detail), time.time())); self.db.commit()
    def traces(self, limit=100):
        return [{"agent": a, "action": b, "detail": c} for a, b, c in self.db.execute(
            "SELECT agent,action,detail FROM traces ORDER BY id DESC LIMIT ?", (limit,))][::-1]

    # --- full context surface (mirrors Meko tools, offline) ---
    def capture_conversation(self, session, agent, user_text, agent_text):
        with self._lock:
            self.db.execute("INSERT INTO conversations(session,agent,input,output,ts) VALUES(?,?,?,?,?)",
                            (session, agent, redact(user_text), redact(agent_text), time.time())); self.db.commit()
        return {"conversation_id": session, "captured": True}
    def seed_knowledge(self, title, body, agent="resolver-1"):
        with self._lock:
            self.db.execute("INSERT INTO knowledge(title,body,agent,ts) VALUES(?,?,?,?)",
                            (redact(title), redact(body), agent, time.time())); self.db.commit()
        return {"seeded": title}
    def knowledge_search(self, query, agent="triage-1", limit=3):
        words = keywords(query); out = []
        for title, body in self.db.execute("SELECT title,body FROM knowledge"):
            score = len(words & keywords(title + " " + body)) / max(len(words), 1)
            if score >= 0.34:
                out.append({"title": title, "snippet": body[:240], "score": round(score, 2)})
        return sorted(out, key=lambda h: -h["score"])[:limit]
    def artifact_put(self, filename, text, agent="auditor-1"):
        body = redact(text)
        digest = hashlib.sha256(body.encode()).hexdigest()
        with self._lock:
            self.db.execute("INSERT OR REPLACE INTO artifacts(hash,filename,body,agent,ts) VALUES(?,?,?,?,?)",
                            (digest, filename, body, agent, time.time())); self.db.commit()
        return {"content_hash": digest, "filename": filename, "hash_verified": True}
    def context_search(self, query, agent="triage-1"):
        hit = self.recall_similar("resolution", query)
        return {"memory": [hit] if hit else [], "knowledge_base": self.knowledge_search(query, agent),
                "conversation": [{"input": i, "output": o} for i, o in self.db.execute(
                    "SELECT input,output FROM conversations ORDER BY id DESC LIMIT 3")]}
    def learning_status(self):
        rows = self.traces(1000); acts = {}
        for r in rows: acts[r["action"]] = acts.get(r["action"], 0) + 1
        total = acts.get("miss", 0) + acts.get("reuse", 0) + acts.get("knowledge-hit", 0)
        return {"actions": acts, "tickets_seen": total,
                "answered_from_context": acts.get("reuse", 0) + acts.get("knowledge-hit", 0),
                "reuse_rate": round((acts.get("reuse", 0) + acts.get("knowledge-hit", 0)) / total, 3) if total else 0}

class MekoError(RuntimeError):
    pass

class MekoDatapack:
    """Meko Cloud adapter over MCP streamable HTTP (official tool names).

    remember -> memory_add, recall/recall_similar -> memory_search,
    trace -> memory_add(kind=trace), traces -> memory_get_all.
    `transport` is injectable for tests: callable(url, body_dict, headers)
    -> (response_dict, response_headers_dict).
    """
    def __init__(self, url=None, api_key=None, datapack_id=None, transport=None):
        self.url = url or os.environ.get("MEKO_MCP_URL", MEKO_MCP_URL)
        self.api_key = api_key or os.environ.get("MEKO_API_KEY") or os.environ.get("MEKO_TOKEN", "")
        self.datapack_id = datapack_id or os.environ.get("MEKO_DATAPACK_ID", "")
        self._transport = transport or self._http
        self._ids = itertools.count(1)
        self._session = None
        self._initialized = False
    def _http(self, url, body, headers):
        req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                raw, resp_headers = r.read().decode("utf-8", "replace"), dict(r.headers)
        except urllib.error.HTTPError as e:
            raise MekoError(f"Meko HTTP {e.code}: {e.read().decode('utf-8','replace')[:300]}") from e
        except urllib.error.URLError as e:
            raise MekoError(f"Meko unreachable: {e.reason}") from e
        if not raw.strip():
            return {}, resp_headers
        for line in raw.splitlines():  # streamable HTTP may answer as SSE
            if line.startswith("data:"):
                return json.loads(line[5:].strip()), resp_headers
        return json.loads(raw), resp_headers
    def _rpc(self, method, params):
        headers = {"Content-Type": "application/json",
                   "Accept": "application/json, text/event-stream",
                   "User-Agent": "meko-mcp-installer/1.0"}  # required by Meko Cloud
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        if self._session:
            headers["Mcp-Session-Id"] = self._session
        body = {"jsonrpc": "2.0", "id": next(self._ids), "method": method, "params": params}
        resp, resp_headers = self._transport(self.url, body, headers)
        self._session = resp_headers.get("Mcp-Session-Id") or resp_headers.get("mcp-session-id") or self._session
        if isinstance(resp, dict) and resp.get("error"):
            raise MekoError(f"Meko {method} error: {json.dumps(resp['error'])[:300]}")
        return resp.get("result", {}) if isinstance(resp, dict) else {}
    def _ensure_init(self):
        if self._initialized:
            return
        self._rpc("initialize", {"protocolVersion": "2025-03-26", "capabilities": {},
                                 "clientInfo": {"name": "never-solve-it-twice", "version": "1.0"}})
        self._initialized = True
    def _call(self, tool, args):
        self._ensure_init()
        if self.datapack_id:
            args = {**args, "datapack_id": self.datapack_id}
        result = self._rpc("tools/call", {"name": tool, "arguments": args})
        if isinstance(result, dict) and result.get("isError"):
            raise MekoError(f"Meko tool {tool} failed: {json.dumps(result)[:300]}")
        # Official contract: an error-shaped envelope is a FAILURE, never an
        # empty result. Only a successful empty results array proves empty.
        probe = result.get("structuredContent", result) if isinstance(result, dict) else result
        if isinstance(probe, dict) and (probe.get("error") or
                (isinstance(probe.get("detail"), str) and probe.get("detail"))):
            raise MekoError(f"Meko tool {tool} failed: {json.dumps(probe)[:300]}")
        for text in self._texts(result) if isinstance(result, dict) else []:
            if text.startswith(("Error ", "Error:", "[Errno")):
                raise MekoError(f"Meko tool {tool} failed: {text[:300]}")
        return result
    @staticmethod
    def _texts(result):
        """Pull memory texts out of a tool result, whatever envelope Meko uses."""
        out = []
        def walk(node):
            if isinstance(node, dict):
                for field in ("text", "content", "memory"):
                    if isinstance(node.get(field), str):
                        out.append(node[field])
                for v in node.values():
                    walk(v)
            elif isinstance(node, list):
                for v in node:
                    walk(v)
        walk(result)
        return out
    def _search_payloads(self, query, agent, limit=10):
        result = self._call("memory_search", {"query": query, "agent_id": agent, "limit": limit})
        payloads = []
        for text in self._texts(result):
            try:
                payload = json.loads(text)
            except (ValueError, TypeError):
                continue
            if isinstance(payload, dict) and payload.get("nsit") == 1:
                payloads.append(payload)
        return payloads
    def remember(self, kind, key, value, agent):
        prior = self.recall(kind, key) if kind == "resolution" else None
        version = (prior["version"] + 1) if prior else 1
        payload = _payload(kind, key, value, agent); payload["version"] = version
        self._call("memory_add", {"text": json.dumps(payload), "agent_id": agent,
                                  "metadata": {"kind": kind, "key": key, "app": "never-solve-it-twice"}})
        return version
    def recall(self, kind, key, agent="triage-1"):
        for payload in self._search_payloads(key, agent):
            if payload.get("kind") == kind and payload.get("key") == key:
                return _hit(payload)
        return None
    def recall_similar(self, kind, text, threshold=0.45, agent="triage-1"):
        words = keywords(text)
        best = None
        for payload in self._search_payloads(redact(text), agent):
            if payload.get("kind") != kind or not _hit(payload):
                continue
            stored = set(payload["value"].get("_kw", [])) if isinstance(payload.get("value"), dict) else set()
            score = len(words & stored) / len(words | stored) if stored and words else 0
            # Meko semantic search already ranked it; keyword score is our
            # precision gate so a vague semantic neighbour never auto-solves.
            if score >= threshold and (best is None or score > best[0]):
                best = (score, _hit(payload, score))
        return best[1] if best else None
    def trace(self, agent, action, detail):
        payload = _payload("trace", action, redact(detail), agent)
        self._call("memory_add", {"text": json.dumps(payload), "agent_id": agent,
                                  "metadata": {"kind": "trace", "action": action,
                                               "app": "never-solve-it-twice"}})
    def traces(self, limit=100, agent="auditor-1"):
        # memory_get_all pages (20 default, page_size<=100, total_pages):
        # fetch every page or the audit silently truncates once resolutions
        # + traces pass one page. Dedupe (rows can shift while paging) and
        # order by the payload timestamp.
        seen, out, page, total_pages = set(), [], 1, 1
        while page <= min(total_pages, 20):
            result = self._call("memory_get_all", {"agent_id": agent, "page": page,
                                                   "page_size": 100})
            probe = result.get("structuredContent", result) if isinstance(result, dict) else {}
            if isinstance(probe, dict) and isinstance(probe.get("total_pages"), int):
                total_pages = probe["total_pages"]
            for text in self._texts(result):
                if text in seen:
                    continue
                seen.add(text)
                try:
                    payload = json.loads(text)
                except (ValueError, TypeError):
                    continue
                if isinstance(payload, dict) and payload.get("nsit") == 1 and payload.get("kind") == "trace":
                    out.append((payload.get("ts", 0),
                                {"agent": payload.get("agent", "unknown"),
                                 "action": payload.get("key", ""),
                                 "detail": payload.get("value", "")}))
            page += 1
        return [t for _, t in sorted(out, key=lambda x: x[0])][-limit:]

    # --- full context surface: conversations / knowledge / artifacts / learning ---
    @staticmethod
    def _find_id(result, *names):
        found = []
        def walk(node):
            if isinstance(node, dict):
                for k, v in node.items():
                    if k in names and isinstance(v, (str, int)): found.append(str(v))
                    walk(v)
            elif isinstance(node, list):
                for v in node: walk(v)
            elif isinstance(node, str):
                try: walk(json.loads(node))
                except (ValueError, TypeError): pass
        walk(result); return found[0] if found else None
    def capture_conversation(self, session, agent, user_text, agent_text):
        created = self._call("conversation_create", {"agent_id": agent, "session_id": session,
                              "title": f"support ticket {session}", "metadata": {"app": "never-solve-it-twice"}})
        cid = self._find_id(created, "conversation_id", "id") or session
        self._call("conversation_add_message", {"conversation_id": cid, "agent_id": agent,
                   "input": redact(user_text), "output": redact(agent_text),
                   "plan": ["recall shared memory", "answer or escalate", "trace decision"],
                   "seed": hashlib.sha256((session + agent + redact(user_text)).encode()).hexdigest()[:32]})
        return {"conversation_id": cid, "captured": True}
    def knowledge_search(self, query, agent="triage-1", limit=3):
        result = self._call("knowledgebase_search", {"query": redact(query), "agent_id": agent, "limit": limit})
        words = keywords(query); out = []
        for text in self._texts(result):
            if len(text) < 20: continue
            score = len(words & keywords(text)) / max(len(words), 1)
            if score >= 0.34:
                out.append({"title": "knowledge base", "snippet": text[:240], "score": round(score, 2)})
        return out[:limit]
    def artifact_put(self, filename, text, agent="auditor-1"):
        body = redact(text).encode()
        digest = hashlib.sha256(body).hexdigest()
        result = self._call("artifact_put", {"filename": filename, "agent_id": agent,
                            "content_type": "text/markdown",
                            "content_base64": base64.b64encode(body).decode()})
        returned = self._find_id(result, "content_hash")
        if returned and returned != digest:
            raise MekoError(f"artifact_put hash mismatch: sent {digest[:12]} got {returned[:12]}")
        return {"content_hash": returned or digest, "filename": filename,
                "hash_verified": bool(returned)}
    @staticmethod
    def _unwrap(result):
        if isinstance(result, dict) and isinstance(result.get("structuredContent"), dict):
            return result["structuredContent"]
        return result
    def context_search(self, query, agent="triage-1"):
        return self._unwrap(self._call("context_search",
                            {"query": redact(query), "agent_id": agent, "limit": 5}))
    def learning_status(self):
        return self._unwrap(self._call("selflearning_status", {"last": "14d"}))

class SupportFleet:
    """Triage/resolver/auditor over ONE datapack. Every ticket turn is captured
    as a conversation (Meko extracts durable facts from it), recall tries
    shared memory then the knowledge base, and context-layer failures are
    recorded in `context_errors` instead of silently swallowing answers."""
    def __init__(self, pack):
        self.pack = pack; self.context_errors = []
    def _capture(self, session, agent, ticket, outcome):
        try:
            self.pack.capture_conversation(session, agent, ticket, outcome)
        except Exception as e:  # conversation capture must not lose the answer
            self.context_errors.append(f"conversation: {e}")
    def handle(self, ticket, agent="triage-1"):
        ticket = redact(ticket); key = fingerprint(ticket)
        hit = self.pack.recall_similar("resolution", ticket)
        if hit:
            self.pack.trace(agent, "reuse", f"ticket {key} solved by {hit['learned_by']} v{hit['version']}")
            self._capture(key, agent, ticket, hit["value"])
            return {"source": "shared-memory", "resolution": hit["value"], "learned_by": hit["learned_by"]}
        try:
            docs = self.pack.knowledge_search(ticket, agent)
        except Exception as e:
            docs = []; self.context_errors.append(f"knowledge: {e}")
        if docs:
            self.pack.trace(agent, "knowledge-hit", f"ticket {key} answered from knowledge base")
            self._capture(key, agent, ticket, docs[0]["snippet"])
            return {"source": "knowledge-base", "resolution": docs[0]["snippet"], "learned_by": "knowledge-base"}
        self.pack.trace(agent, "miss", f"ticket {key} unknown, escalating to resolver")
        self._capture(key, agent, ticket, "escalated to resolver")
        return {"source": "needs-resolver", "key": key}
    def resolve(self, ticket, resolution, agent="resolver-1"):
        ticket = redact(ticket); key = fingerprint(ticket)
        v = self.pack.remember("resolution", key,
                               {"resolution": redact(resolution), "_kw": sorted(keywords(ticket))}, agent)
        self.pack.trace(agent, "learn", f"ticket {key} resolution stored v{v}")
        self._capture(key, agent, ticket, redact(resolution))
        return v
    def feedback(self, ticket, worked, agent="triage-1"):
        """Learning loop: a failed reuse is traced so the next resolve() versions over it."""
        key = fingerprint(redact(ticket))
        self.pack.trace(agent, "feedback-ok" if worked else "feedback-failed",
                        f"ticket {key} reuse {'confirmed' if worked else 'FAILED, needs re-resolve'}")
        return {"ticket": key, "worked": bool(worked)}
    def publish_report(self, text, agent="auditor-1"):
        return self.pack.artifact_put("never-solve-it-twice-report.md", text, agent)
    def context(self, query, agent="triage-1"): return self.pack.context_search(query, agent)
    def learning(self): return self.pack.learning_status()
    def audit(self): return self.pack.traces()  # "why did the agent do that?" in one call

def make_pack():
    if os.environ.get("MEKO_API_KEY") or os.environ.get("MEKO_TOKEN"):
        return MekoDatapack()
    return LocalDatapack(os.environ.get("NSIT_DB", "datapack.db"))

def demo():
    fleet = SupportFleet(LocalDatapack(":memory:"))
    t1 = "Customer cannot login after password reset, session cookie rejected"
    print("1st ticket:", fleet.handle(t1, "triage-1"))
    fleet.resolve(t1, "Clear stale session cookie; reissue with SameSite=Lax after reset.")
    print("2nd ticket (other agent):", fleet.handle(
        "Login fails for customer, password reset done, session cookie rejected", "triage-2"))
    print("3rd ticket (unrelated):", fleet.handle("Printer offline on floor 3, paper jam", "triage-2"))
    print("audit trail:"); [print(" ", t) for t in fleet.audit()]

if __name__ == "__main__":
    demo()
