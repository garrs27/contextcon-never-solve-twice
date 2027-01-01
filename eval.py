"""Honest local metrics for the submission packet (synthetic tickets).

Measures paraphrase recall: 12 known issues, each re-asked in different
wording by a different agent, plus 6 unrelated tickets that must miss.
Run: python3 eval.py  (local datapack; rerun against Meko once wired).
"""
from app import LocalDatapack, SupportFleet

CASES = [
    ("Customer cannot login after password reset, session cookie rejected",
     "Login fails, password reset done, session cookie rejected",
     "Clear stale session cookie; reissue SameSite=Lax."),
    ("Invoice PDF download returns blank page in Chrome",
     "Blank page when downloading invoice PDF with Chrome",
     "Disable PDF viewer extension; serve Content-Disposition attachment."),
    ("API rate limit 429 on bulk export endpoint",
     "Bulk export API hits 429 rate limit",
     "Page export at 500 rows; respect Retry-After."),
    ("Mobile app crashes opening camera on Android 14",
     "Android 14 camera crash when opening mobile app",
     "Request CAMERA permission before preview start."),
    ("Webhook deliveries failing with TLS handshake error",
     "TLS handshake error on webhook delivery",
     "Renew expired intermediate certificate chain."),
    ("Search results stale after product price update",
     "Product price update not reflected, search results stale",
     "Invalidate search index cache on price write."),
    ("Two factor SMS code arrives ten minutes late",
     "SMS two factor code delayed ten minutes",
     "Fail over to secondary SMS provider for that region."),
    ("CSV import rejects rows with quoted commas",
     "Quoted commas in CSV rows rejected on import",
     "Parse with csv module, not split(',')."),
    ("Dashboard chart timezone shows UTC instead of local",
     "Chart on dashboard in UTC, local timezone expected",
     "Pass user timezone to chart formatter."),
    ("Password reset email lands in spam folder",
     "Reset password email going to spam",
     "Align SPF/DKIM for the sending subdomain."),
    ("File upload over 10MB times out on slow connection",
     "Upload timeout for files over 10MB, slow connection",
     "Chunked resumable upload, 2MB parts."),
    ("Duplicate charge after checkout retry button",
     "Checkout retry caused duplicate charge",
     "Idempotency key per checkout attempt."),
]
UNRELATED = ["Printer offline floor 3 paper jam", "Office wifi password rotation",
             "New laptop provisioning request", "Conference room booking conflict",
             "Payroll direct deposit change", "Badge access for visitor"]

def main():
    fleet = SupportFleet(LocalDatapack(":memory:"))
    for ticket, _, fix in CASES:
        fleet.resolve(ticket, fix)
    hits = sum(fleet.handle(q, "triage-2")["source"] == "shared-memory" for _, q, _ in CASES)
    false_pos = sum(fleet.handle(q, "triage-2")["source"] == "shared-memory" for q in UNRELATED)
    print(f"paraphrase recall: {hits}/{len(CASES)} = {hits/len(CASES):.0%}")
    print(f"false positives:   {false_pos}/{len(UNRELATED)}")
    print("resolver escalations avoided on repeat tickets:", hits)
    print(f"baseline without shared memory: {len(CASES)} resolver calls; with: {len(CASES)-hits}")
    print("assumption-labelled impact: at 15 min/resolver ticket, "
          f"{hits*15} resolver-minutes saved per {len(CASES)} repeat tickets")
    print("note: synthetic local benchmark; Meko semantic search replaces the")
    print("keyword gate's candidate generation once the live datapack is wired.")

if __name__ == "__main__":
    main()
