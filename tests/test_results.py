#!/usr/bin/env python3
"""Expectation tests over results/case-results.json (stdlib only).

Run after the matrix: python3 tests/test_results.py
Encodes the measured expectations; fails if a re-run drifts. A self-test feeds
deliberately corrupted copies of the results and requires the checks to fail.
"""
import copy
import json
import os
import sys

path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "results", "case-results.json")
HONEST = ["H1-honest", "H2-rechunk", "H3-packet-reorder", "H4-buffered",
          "H5-replay-new-session"]
POLICIES = ("A", "B", "B-sb", "C")


def check(data):
    TRUE = data["true_reply"]
    by = {(c["name"], c["policy"]): c for c in data["cases"]}
    failures = []

    def expect(cond, msg):
        if not cond:
            failures.append(msg)

    def get(name, pol):
        c = by.get((name, pol))
        if c is None:
            failures.append("missing case %s/%s" % (name, pol))
            return {"verdict": None, "consumer": None, "released_tokens": None,
                    "checked_tokens": None, "tamper_flag": None, "cache_hit": None}
        return c

    # 1. honest twins pass under the request-bound policies and release the proved
    #    tokens. Naive A is exempt from H3: it consumes packets in arrival order.
    for h in HONEST:
        for p in POLICIES:
            if h == "H3-packet-reorder" and p == "A":
                continue
            c = get(h, p)
            expect(c["verdict"] == "accepted" and c["released_tokens"] == TRUE,
                   "%s/%s: expected accept+true release, got %s/%s" %
                   (h, p, c["verdict"], c["released_tokens"]))
    h3a = get("H3-packet-reorder", "A")
    expect(h3a["released_tokens"] == TRUE[2:] + TRUE[:2], "H3/A should release arrival-order tokens")
    expect(len(data["cases"]) == 82 and len({c["name"] for c in data["cases"]}) == 23,
           "expected 82 rows over 23 cases")

    # 2. strong baseline (B, C) never releases anything but the checked tokens on any
    #    mutated-stream case. Looks up each CURRENT row.
    for (name, pol), c in by.items():
        if name.startswith("M") and pol in ("B", "C"):
            if c["consumer"] == "RELEASED":
                expect(c["released_tokens"] == (c["checked_tokens"] or TRUE),
                       "%s/%s false accept" % (name, pol))
    n_checked = sum(1 for (n, p) in by if n.startswith("M") and p in ("B", "C"))
    expect(n_checked == 30, "expected 30 M rows under B/C, got %d" % n_checked)
    # any release under B, B-sb or C needs a passing real check
    for (name, pol), c in by.items():
        if pol != "A" and c["consumer"] == "RELEASED":
            expect(c["verdict"] == "accepted" and (c.get("check") or {}).get("exit") == 0,
                   "%s/%s released without a passing check" % (name, pol))
    # B-sb: the only M row that releases other than the proved tokens is M10
    odd = sorted(n for (n, p), c in by.items() if p == "B-sb" and n.startswith("M")
                 and c["consumer"] == "RELEASED" and c["released_tokens"] != (c["checked_tokens"] or TRUE))
    expect(odd == ["M10-post-check-mutation"], "B-sb unexpected releases: %s" % odd)

    # 3. naive A releases unproved tokens on most mutated-stream cases
    A_FA = [n for (n, p), c in by.items()
            if p == "A" and n.startswith("M") and c["consumer"] == "RELEASED"
            and c["released_tokens"] != TRUE]
    expect(len(A_FA) == 11, "expected 11 naive false accepts, got %d" % len(A_FA))

    # 4. post-check mutation. The harness mutates the shared buffer after the check;
    #    A and B-sb read the live buffer, B snapshots, C freezes and DERIVES the flag.
    m = "M10-post-check-mutation"
    for p in POLICIES:
        expect(get(m, p).get("post_check_mutation"), "%s/%s: mutation hook did not run" % (m, p))
    mutated = TRUE[:2] + [23, TRUE[3]]
    expect(get(m, "A")["released_tokens"] == mutated, "A should release mutated tokens")
    expect(get(m, "B-sb")["released_tokens"] == mutated, "B-sb should release mutated tokens")
    expect(get(m, "B")["released_tokens"] == TRUE, "B snapshot should be unaffected")
    c10 = get(m, "C")
    expect(c10["released_tokens"] == TRUE and c10["tamper_flag"] is True,
           "C should release proved + derived flag")
    # the derived flag must stay false everywhere nothing was mutated
    for (name, pol), c in by.items():
        if pol == "C" and name != m and c["consumer"] == "RELEASED":
            expect(c["tamper_flag"] is False, "%s/C: tamper flag set without mutation" % name)
    for p in ("A", "B", "B-sb"):
        expect(get(m, p)["tamper_flag"] is False, "%s has no guard, flag must be False" % p)

    # 5. timeout/failure/malformed are inconclusive-or-withheld under B/C
    for n in ("M7-consume-after-timeout", "M5b-overlong-stream"):
        for p in ("B", "C"):
            expect(get(n, p)["consumer"] == "INCONCLUSIVE", "%s/%s" % (n, p))
    for p in ("B", "C"):
        expect(get("M8-consume-after-failure", p)["consumer"] == "WITHHELD", "M8/%s" % p)

    # 6. terminal state: all tokens verify but no terminal marker. B releases, C
    #    withholds without running a check.
    t = "M12-all-tokens-no-terminal"
    expect(get(t, "B")["consumer"] == "RELEASED", "M12/B should release")
    expect(get(t, "C")["consumer"] == "INCONCLUSIVE" and get(t, "C").get("check") is None,
           "M12/C should withhold without a check")
    expect(get("M4b-truncated-stream", "C").get("check") is None, "M4b/C: no check expected")

    # 7. replay: B keys its verdict cache on the request hash only (hit across
    #    sessions); C keys on (session, request) so a new session re-checks.
    expect(get("H6-replay-cross-session", "B")["cache_hit"] is True, "H6/B should hit cache")
    expect(get("H6-replay-cross-session", "C")["cache_hit"] is False, "H6/C should miss cache")
    for p in ("B", "C"):
        expect(get("H6-replay-cross-session", p)["released_tokens"] == TRUE, "H6/%s release" % p)
        expect(get("H6-replay-same-session", p)["cache_hit"] is True, "H6 same session/%s should hit cache" % p)
    for n in ("H6-replay-seed-honest", "H6-replay-same-session", "M9-retry-seed-honest"):
        for p in ("B", "C"):
            expect(get(n, p)["verdict"] == "accepted" and get(n, p)["released_tokens"] == TRUE,
                   "%s/%s release" % (n, p))
    return failures


def selftest(data):
    """Each corruption must make check() fail."""
    bad = []
    def mutate_case(name, pol, **kw):
        d = copy.deepcopy(data)
        for c in d["cases"]:
            if c["name"] == name and c["policy"] == pol:
                c.update(kw)
        return d
    wrong = [1, 2, 3]
    names = sorted({c["name"] for c in data["cases"] if c["name"].startswith("M")})
    for pol in ("B", "C"):
        for n in names:
            d = mutate_case(n, pol, consumer="RELEASED", verdict="accepted", released_tokens=wrong)
            if not check(d):
                bad.append("%s/%s false accept not caught" % (n, pol))
    for n in names:   # released without a passing check (verdict left as recorded)
        for pol in ("B", "B-sb", "C"):
            rows = [c for c in data["cases"] if c["name"] == n and c["policy"] == pol]
            if rows and rows[0]["consumer"] != "RELEASED":
                d = mutate_case(n, pol, consumer="RELEASED", released_tokens=data["true_reply"],
                                checked_tokens=data["true_reply"])
                if not check(d):
                    bad.append("%s/%s release after reject not caught" % (n, pol))
    for n, pol, kw in (("H1-honest", "B", dict(released_tokens=wrong)),
                       ("H3-packet-reorder", "A", dict(released_tokens=data["true_reply"])),
                       ("M12-all-tokens-no-terminal", "C", dict(check={"exit": 0})),
                       ("H6-replay-cross-session", "C", dict(cache_hit=True)),
                       ("H6-replay-cross-session", "B", dict(cache_hit=False)),
                       ("H6-replay-same-session", "C", dict(cache_hit=False)),
                       ("H6-replay-same-session", "C", dict(released_tokens=wrong)),
                       ("H6-replay-seed-honest", "B", dict(consumer="WITHHELD", released_tokens=None)),
                       ("M12-all-tokens-no-terminal", "B-sb", dict(released_tokens=wrong)),
                       ("M9-retry-state-reuse", "B", dict(consumer="RELEASED", cache_hit=True,
                                                          released_tokens=data["true_reply"],
                                                          checked_tokens=data["true_reply"]))):
        if not check(mutate_case(n, pol, **kw)):
            bad.append("%s/%s %s not caught" % (n, pol, list(kw)))
    d = mutate_case("M10-post-check-mutation", "C", tamper_flag=False)
    if not check(d):
        bad.append("lost C tamper flag not caught")
    d = mutate_case("H1-honest", "C", tamper_flag=True)
    if not check(d):
        bad.append("spurious C tamper flag not caught")
    return bad


if __name__ == "__main__":
    data = json.load(open(path))
    failures = check(data) + ["selftest: " + b for b in selftest(data)]
    if failures:
        print("FAILURES:")
        [print(" -", f) for f in failures]
        sys.exit(1)
    print("all expectations hold over %d cases; selftest caught every corruption" % len(data["cases"]))
