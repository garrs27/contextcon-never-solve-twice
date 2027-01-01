import sys; sys.path.insert(0, "..")
from app import LocalDatapack, SupportFleet, fingerprint
def test_second_agent_reuses_first_resolution():
    f = SupportFleet(LocalDatapack(":memory:"))
    t = "Customer cannot login after password reset, session cookie rejected"
    assert f.handle(t)["source"] == "needs-resolver"
    f.resolve(t, "Clear stale session cookie.")
    hit = f.handle("Login fails customer password reset session cookie rejected", "triage-2")
    assert hit["source"] == "shared-memory" and hit["learned_by"] == "resolver-1"
def test_audit_trail_complete():
    f = SupportFleet(LocalDatapack(":memory:")); f.handle("printer offline on floor 3")
    assert [t["action"] for t in f.audit()] == ["miss"]
