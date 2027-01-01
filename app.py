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
import hashlib, itertools, json, os, re, sqlite3, threading, time, urllib.error, urllib.request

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
    return {"nsit": 1, "kind": kind, "key": key, "value": value, "agent": agent}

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
        result = self._call("memory_get_all", {"agent_id": agent, "page": 1,
                                               "page_size": min(limit, 100)})
        out = []
        for text in self._texts(result):
            try:
                payload = json.loads(text)
            except (ValueError, TypeError):
                continue
            if isinstance(payload, dict) and payload.get("nsit") == 1 and payload.get("kind") == "trace":
                out.append({"agent": payload.get("agent", "unknown"),
                            "action": payload.get("key", ""), "detail": payload.get("value", "")})
        return out[-limit:]

class SupportFleet:
    def __init__(self, pack): self.pack = pack
    def handle(self, ticket, agent="triage-1"):
        ticket = redact(ticket)
        key = fingerprint(ticket)
        hit = self.pack.recall_similar("resolution", ticket)
        if hit:
            self.pack.trace(agent, "reuse", f"ticket {key} solved by {hit['learned_by']} v{hit['version']}")
            return {"source": "shared-memory", "resolution": hit["value"], "learned_by": hit["learned_by"]}
        self.pack.trace(agent, "miss", f"ticket {key} unknown, escalating to resolver")
        return {"source": "needs-resolver", "key": key}
    def resolve(self, ticket, resolution, agent="resolver-1"):
        ticket = redact(ticket)
        key = fingerprint(ticket)
        v = self.pack.remember("resolution", key,
                               {"resolution": redact(resolution), "_kw": sorted(keywords(ticket))}, agent)
        self.pack.trace(agent, "learn", f"ticket {key} resolution stored v{v}")
        return v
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
