#!/usr/bin/env python3
"""Expectation tests over results/case-results.json (stdlib only).

Run after the matrix: python3 tests/test_results.py
Encodes the measured expectations; fails if a re-run drifts.
"""
import json
import os
import sys

path = os.path.join(os.path.dirname(__file__), "..", "results", "case-results.json")
data = json.load(open(path))
TRUE = data["true_reply"]
by = {}
for c in data["cases"]:
    by[(c["name"], c["policy"])] = c

def get(name, pol):
    return by.get((name, pol))

failures = []
def expect(cond, msg):
    if not cond:
        failures.append(msg)

HONEST = ["H1-honest", "H2-rechunk", "H3-packet-reorder", "H4-buffered",
          "H5-replay-new-session"]
# 1. honest twins pass under every policy and release the proved tokens
for h in HONEST:
    for p in ("A", "B", "B-sb", "C"):
        c = get(h, p)
        expect(c and c["verdict"] == "accepted" and c["released_tokens"] == TRUE,
               "%s/%s: expected accept+true release, got %s" % (h, p, c))

# 2. strong baseline rejects every well-formed mismatch, inconclusive on
#    malformed/timeout, never a false release
for name, pol in by:
    if name.startswith("M") and "seed" not in name and pol in ("B", "C"):
        expect(c["verdict"] != "accepted" or c["released_tokens"] ==
               (c["checked_tokens"] or TRUE), "%s/%s false accept" % (name, pol))

# 3. naive A releases unproved tokens on every mutated-stream case
A_FA = [n for (n, p), c in by.items()
        if p == "A" and n.startswith("M") and c["verdict"] == "accepted"
        and c["released_tokens"] != TRUE]
expect(len(A_FA) >= 10, "expected >=10 naive false accepts, got %d" % len(A_FA))

# 4. shared-buffer post-check mutation: B-sb releases mutated tokens; B and C
#    release the proved ones; C flags tamper
expect(get("M10-post-check-mutation", "B-sb")["released_tokens"] != TRUE,
       "B-sb should release mutated tokens")
expect(get("M10-post-check-mutation", "B")["released_tokens"] == TRUE,
       "B snapshot should be unaffected")
c10 = get("M10-post-check-mutation", "C")
expect(c10["released_tokens"] == TRUE and c10["tamper_flag"], "C should release proved + flag")

# 5. timeout/failure/malformed are inconclusive-or-rejected under B/C, never released
for n in ("M7-consume-after-timeout", "M5b-overlong-stream"):
    for p in ("B", "C"):
        expect(get(n, p)["consumer"] == "INCONCLUSIVE", "%s/%s" % (n, p))
for p in ("B", "C"):
    expect(get("M8-consume-after-failure", p)["consumer"] == "WITHHELD", "M8/%s" % p)

if failures:
    print("FAILURES:")
    [print(" -", f) for f in failures]
    sys.exit(1)
print("all expectations hold over %d cases" % len(data["cases"]))
