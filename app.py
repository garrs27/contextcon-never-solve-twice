"""Never Solve It Twice — multi-agent support with one shared, governed memory.

ContextCon (Yugabyte/Meko) submission prototype.
Memory layer: Meko MCP endpoint when MEKO_MCP_URL is set (adapter below);
otherwise a local SQLite datapack with the identical interface, so the demo
runs anywhere and the swap to Meko is configuration, not a rewrite.
"""
import hashlib, json, os, sqlite3, time, urllib.request

class LocalDatapack:
    """Shared memory + decision traces (Meko datapack interface, local impl)."""
    def __init__(self, path="datapack.db"):
        self.db = sqlite3.connect(path)
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS memory(id INTEGER PRIMARY KEY, kind TEXT, key TEXT, value TEXT, agent TEXT, ts REAL, version INTEGER);
        CREATE TABLE IF NOT EXISTS traces(id INTEGER PRIMARY KEY, agent TEXT, action TEXT, detail TEXT, ts REAL);
        """)
    def remember(self, kind, key, value, agent):
        v = (self.db.execute("SELECT COALESCE(MAX(version),0)+1 FROM memory WHERE kind=? AND key=?", (kind, key)).fetchone()[0])
        self.db.execute("INSERT INTO memory(kind,key,value,agent,ts,version) VALUES(?,?,?,?,?,?)",
                        (kind, key, json.dumps(value), agent, time.time(), v)); self.db.commit(); return v
    def recall(self, kind, key):
        r = self.db.execute("SELECT value,agent,version FROM memory WHERE kind=? AND key=? ORDER BY version DESC LIMIT 1", (kind, key)).fetchone()
        return None if not r else {"value": json.loads(r[0]), "learned_by": r[1], "version": r[2]}
    def trace(self, agent, action, detail):
        self.db.execute("INSERT INTO traces(agent,action,detail,ts) VALUES(?,?,?,?)", (agent, action, detail, time.time())); self.db.commit()
    def traces(self):
        return [{"agent": a, "action": b, "detail": c} for a, b, c in self.db.execute("SELECT agent,action,detail FROM traces ORDER BY id")]
    def recall_similar(self, kind, text, threshold=0.45):
        """Keyword-overlap recall: same bug, different wording still hits."""
        words = keywords(text); best = None
        for key, value, agent, version in self.db.execute(
                "SELECT key,value,agent,version FROM memory WHERE kind=?", (kind,)):
            stored = set(json.loads(value).get("_kw", [])) if isinstance(json.loads(value), dict) else set()
            if not stored: continue
            score = len(words & stored) / len(words | stored)
            if score >= threshold and (best is None or score > best[0]):
                best = (score, {"value": json.loads(value)["resolution"], "learned_by": agent, "version": version, "score": round(score,2)})
        return best[1] if best else None

class MekoDatapack:
    """Adapter for Meko's single MCP endpoint (set MEKO_MCP_URL + MEKO_TOKEN).
    Same interface as LocalDatapack; each call is one MCP tools/call request."""
    def __init__(self, url=None, token=None):
        self.url = url or os.environ["MEKO_MCP_URL"]; self.token = token or os.environ.get("MEKO_TOKEN", "")
    def _call(self, tool, args):
        req = urllib.request.Request(self.url, data=json.dumps(
            {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": args}}).encode(),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {self.token}"})
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read())["result"]
    def remember(self, kind, key, value, agent): return self._call("memory_store", {"kind": kind, "key": key, "value": value, "agent": agent})
    def recall(self, kind, key): return self._call("memory_recall", {"kind": kind, "key": key})
    def trace(self, agent, action, detail): return self._call("trace_record", {"agent": agent, "action": action, "detail": detail})
    def traces(self): return self._call("trace_list", {})

def keywords(text):
    return set(w.strip(".,!?").lower() for w in text.split() if len(w) > 3)
def fingerprint(text):
    return hashlib.sha256(" ".join(sorted(keywords(text))).encode()).hexdigest()[:16]

class SupportFleet:
    def __init__(self, pack): self.pack = pack
    def handle(self, ticket, agent="triage-1"):
        key = fingerprint(ticket)
        hit = self.pack.recall_similar("resolution", ticket) if hasattr(self.pack, "recall_similar") else self.pack.recall("resolution", key)
        if hit:
            self.pack.trace(agent, "reuse", f"ticket {key} solved by {hit['learned_by']} v{hit['version']}")
            return {"source": "shared-memory", "resolution": hit["value"], "learned_by": hit["learned_by"]}
        self.pack.trace(agent, "miss", f"ticket {key} unknown, escalating to resolver")
        return {"source": "needs-resolver", "key": key}
    def resolve(self, ticket, resolution, agent="resolver-1"):
        key = fingerprint(ticket)
        v = self.pack.remember("resolution", key, {"resolution": resolution, "_kw": sorted(keywords(ticket))}, agent)
        self.pack.trace(agent, "learn", f"ticket {key} resolution stored v{v}")
        return v
    def audit(self): return self.pack.traces()  # "why did the agent do that?" in one call

def demo():
    fleet = SupportFleet(LocalDatapack(":memory:"))
    t1 = "Customer cannot login after password reset, session cookie rejected"
    print("1st ticket:", fleet.handle(t1, "triage-1"))
    fleet.resolve(t1, "Clear stale session cookie; reissue with SameSite=Lax after reset.")
    print("2nd ticket (other agent):", fleet.handle(
        "Login fails for customer, password reset done, session cookie rejected", "triage-2"))
    print("audit trail:"); [print(" ", t) for t in fleet.audit()]

if __name__ == "__main__":
    demo()
