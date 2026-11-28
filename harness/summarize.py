#!/usr/bin/env python3
"""Summarize results/case-results.json -> results/summary.json + printed table.

Counts:
- honest cases (H*): RELEASED with tokens == proved tokens is correct;
  anything else is a false reject.
- adversarial cases (M*): RELEASED with released_tokens != checked/proved
  tokens is a FALSE ACCEPT (consumer got a stream that was not proved).
  WITHHELD/INCONCLUSIVE is correct for B/B-sb/C. For A, "released != proved"
  is the demonstrated flaw.
- M10 is scored on what the consumer finally received vs the proved tokens.
"""
import json
import statistics
import sys

data = json.load(open(sys.argv[1] if len(sys.argv) > 1 else "results/case-results.json"))
TRUE = data["true_reply"]
cases = data["cases"]

per_policy = {}
rows = []
for c in cases:
    p = c["policy"]
    d = per_policy.setdefault(p, {"runs": 0, "accepted": 0, "rejected": 0,
                                  "inconclusive": 0, "false_accept": 0,
                                  "false_reject": 0, "released_unproved": 0})
    d["runs"] += 1
    honest = c["name"].startswith("H") or "seed" in c["name"]
    v = c["verdict"]
    d[v] = d.get(v, 0) + 1
    released = c["consumer"] == "RELEASED"
    proved = c.get("checked_tokens") or TRUE
    got_proved = released and c["released_tokens"] == proved
    fa = fr = False
    if honest:
        fr = not got_proved
    else:
        fa = released and c["released_tokens"] != proved
    d["false_accept"] += fa
    d["false_reject"] += fr
    if released and not got_proved:
        d["released_unproved"] += 1
    rows.append({"case": c["name"], "policy": p, "verdict": v,
                 "consumer": c["consumer"], "released": c["released_tokens"],
                 "proved": proved, "false_accept": fa, "false_reject": fr,
                 "tamper_flag": c.get("tamper_flag"), "cache_hit": c.get("cache_hit"),
                 "check_ms": c["latency_ms"].get("check"),
                 "e2e_ms": c["latency_ms"].get("e2e")})

lat = {}
for r in rows:
    if r["check_ms"] is not None:
        lat.setdefault("check_ms", []).append(r["check_ms"])
    lat.setdefault("e2e_ms", []).append(r["e2e_ms"])
lat_stats = {k: {"n": len(v), "min": min(v), "median": statistics.median(v),
                 "max": max(v)} for k, v in lat.items()}
maxrss = [c["check"]["maxrss_kb"] for c in cases if c.get("check") and c["check"].get("maxrss_kb")]
summary = {"cases_total": len(cases), "per_policy": per_policy,
           "latency_ms": lat_stats,
           "peak_rss_kb_wait4_rusage": max(maxrss) if maxrss else None,
           "seeds": "no randomization; mutations are fixed index+delta edits",
           "rows": rows}
out = sys.argv[2] if len(sys.argv) > 2 else "results/summary.json"
json.dump(summary, open(out, "w"), indent=1)

print("policy   runs  acc  rej  inc  false-accept  false-reject  released-unproved")
for p, d in sorted(per_policy.items()):
    print("%-6s %5d %4d %4d %4d %13d %13d %17d" %
          (p, d["runs"], d["accepted"], d["rejected"], d.get("inconclusive", 0),
           d["false_accept"], d["false_reject"], d["released_unproved"]))
print("latency:", json.dumps(lat_stats))
print("peak RSS (wait4 ru_maxrss):", summary["peak_rss_kb_wait4_rusage"], "KB")
print("wrote", out)
