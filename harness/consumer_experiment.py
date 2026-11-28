#!/usr/bin/env python3
"""Consumer-boundary fault-injection harness for the FlashProve accepted-proof fixture.

Local, self-contained: a fake serving channel delivers token chunks; the client
reassembles an ordered transcript; consumer policies decide what reaches the
consumer. All verdicts come from the REAL integrations/check_proof.py + built
bin/cp_verify on the unchanged fixture proof. No mock verifier.

Run inside the repo checkout (cwd = repo root) with bin/cp_verify built.
Arg: output dir. Writes case-results.json + cases/<case>.<policy>.log there.
"""
import hashlib
import json
import os
import signal
import struct
import sys
import tempfile
import time

REPO = os.getcwd()
EX = os.path.join(REPO, "examples", "accepted-proof")
CHECK = os.path.join(REPO, "integrations", "check_proof.py")
OUT = sys.argv[1] if len(sys.argv) > 1 else "results"
LOGS = os.path.join(OUT, "cases")
os.makedirs(LOGS, exist_ok=True)
os.makedirs(os.path.join(OUT, "tmp"), exist_ok=True)

COMMITMENT_ID = open(os.path.join(EX, "ID.txt")).read().strip()
REQ_BYTES = open(os.path.join(EX, "example.req"), "rb").read()
WORDS = struct.unpack("<%dI" % (len(REQ_BYTES) // 4), REQ_BYTES)
TW = WORDS[:-2]
T, R_FIX, E_FIX = len(TW), WORDS[-2], WORDS[-1]
(Y,) = struct.unpack("<I", open(os.path.join(EX, "example.y"), "rb").read())
PROOF = open(os.path.join(EX, "example.proof"), "rb").read()

P = R_FIX + 1            # prompt length = 61 (positions 0..60)
WIN = E_FIX - R_FIX - 1  # in-window covered tokens = 3 (positions 61..63)
PROMPT = list(WORDS[:P])
TRUE_REPLY = list(WORDS[P:P + WIN]) + [Y]   # [t61,t62,t63,199]


def pack_request(prompt, served):
    """Deterministic client-side request construction (upstream pads token 0).

    prompt: client's own prompt ids (len P=61). served: observed reply ids.
    In-window capacity WIN=3; a 4th observed token is the next token (y file).
    r = P-1 = 60; e covers positions P..P+n-1 (+ y when n==4).
    Returns (request_bytes|None, y_int|None, range_str|None, err|None).
    """
    if len(prompt) != P:
        return None, None, None, "prompt length %d != %d" % (len(prompt), P)
    n = len(served)
    if n > WIN + 1:
        return None, None, None, "served reply too long for fixture window"
    toks = list(prompt) + list(served[:WIN])
    toks += [0] * (T - len(toks))
    y_tok = served[WIN] if n == WIN + 1 else None
    e = P - 1 + n
    return struct.pack("<%dI" % (T + 2), *toks, P - 1, e), y_tok, "%d:%d" % (P - 1, e), None


def run_check(req_bytes, y_file_val, rng, next_tok, timeout=300):
    """Run real check_proof.py; return verdict dict. Named memory method: wait4 rusage."""
    d = tempfile.mkdtemp(prefix="case-", dir=os.path.join(OUT, "tmp"))
    rdir = os.path.join(d, "response")
    os.makedirs(rdir)
    open(os.path.join(rdir, "proof.bin"), "wb").write(PROOF)
    open(os.path.join(rdir, "y.bin"), "wb").write(struct.pack("<I", y_file_val))
    reqf = os.path.join(d, "request.bin")
    open(reqf, "wb").write(req_bytes)
    cmd = [sys.executable, "-B", CHECK, rdir, reqf,
           "--public-key-dir", os.path.join(EX, "ivk"),
           "--parameter-file", os.path.join(EX, "config", "policy.txt"),
           "--scales-file", os.path.join(EX, "config", "KL.bin"),
           "--commitment-id", COMMITMENT_ID,
           "--range", rng, "--end-token", "none"]
    if next_tok is not None:
        cmd += ["--next-token", str(next_tok)]
    env = {"PATH": "/usr/bin:/bin", "TMPDIR": os.path.join(OUT, "tmp")}
    t0 = time.monotonic()
    pid = os.fork()
    if pid == 0:
        fd = os.open(os.path.join(d, "checker.out"), os.O_WRONLY | os.O_CREAT | os.O_TRUNC)
        os.dup2(os.open("/dev/null", os.O_RDONLY), 0)
        os.dup2(fd, 1)
        os.dup2(fd, 2)
        try:
            os.execvpe(cmd[0], cmd, env)
        except BaseException:
            os._exit(2)
    timed_out, status, ru = False, None, None
    while True:
        got, status, ru = os.wait4(pid, os.WNOHANG)
        if got == pid:
            break
        if time.monotonic() > t0 + timeout:
            os.kill(pid, signal.SIGKILL)
            os.wait4(pid, 0)
            timed_out = True
            break
        time.sleep(0.01)
    el = time.monotonic() - t0
    exitcode = None if timed_out else os.waitstatus_to_exitcode(status)
    out = open(os.path.join(d, "checker.out"), errors="replace").read()
    lines = out.splitlines()
    outcome, fields = None, {}
    if len(lines) >= 2 and lines[-2].startswith("result: "):
        for kv in lines[-2][len("result: "):].split():
            if "=" in kv:
                k, v = kv.split("=", 1)
                fields[k] = v
        outcome = fields.get("outcome")
    return {"exit": exitcode, "outcome": outcome, "fields": fields,
            "last_line": lines[-1] if lines else "", "elapsed_ms": round(el * 1000),
            "maxrss_kb": ru.ru_maxrss if ru else None, "timed_out": timed_out,
            "log": out}


def contract_pass(res, rng, next_tok):
    """Upstream pass contract: exit 0 + result outcome=verified/within-limits + own fields."""
    if res["timed_out"] or res["exit"] != 0 or res["outcome"] not in ("verified", "within-limits"):
        return False
    f = res["fields"]
    ok = f.get("commitment_id") == COMMITMENT_ID and f.get("range") == rng
    ok = ok and f.get("claim") == "exact-match" and f.get("record") == "1"
    ok = ok and f.get("request_tokens") == str(T)
    if next_tok is not None:
        ok = ok and f.get("next_token") == str(next_tok)
    return ok


class Channel:
    """Serving channel: reply ids in packets with sequence numbers.

    live_view is ONE shared buffer holding the reply tokens in sequence order.
    Packets are (seq, start, end) slices of it. The server can still write to
    live_view after the check (zero-copy-style serving architecture).
    shuffle=True delivers the packets in reverse arrival order.
    transcript() reassembles by sequence number and returns a COPY (snapshot).
    arrival_stream() is what a naive consumer sees: packets in arrival order,
    read live from the shared buffer. Terminal states: complete/truncated.
    """
    def __init__(self, chunks, terminal="complete", shuffle=False):
        self.terminal = terminal
        self.live_view = sum(chunks, [])
        self.packets, off = [], 0
        for seq, c in enumerate(chunks):
            self.packets.append((seq, off, off + len(c)))
            off += len(c)
        if shuffle:
            self.packets = self.packets[::-1]
        self.y_val = self.live_view[WIN] if len(self.live_view) > WIN else None
    def transcript(self):
        toks = []
        for seq, a, b in sorted(self.packets):
            toks += self.live_view[a:b]
        y = self.y_val if len(toks) == WIN + 1 else None
        return toks, y
    def arrival_stream(self):
        out = []
        for seq, a, b in self.packets:
            out += self.live_view[a:b]
        return out
    def mutate(self, idx, val):
        self.live_view[idx] = val


def checked_transcript(req_bytes, y_tok):
    """The reply tokens the CHECKED request bytes state: positions r+1..e-1 in-window + y."""
    w = struct.unpack("<%dI" % (len(req_bytes) // 4), req_bytes)
    r, e, n = w[-2], w[-1], len(w) - 2
    out = list(w[r + 1:min(e, n)])
    if e == n and y_tok is not None:
        out.append(y_tok)
    return out


def consumer_case(name, policy, channel, check_timeout=300,
                  session="s1", verdict_cache=None, y_served=None,
                  post_check=None):
    t_buf0 = time.monotonic()
    served, y_obs = channel.transcript()
    t_buffer = time.monotonic() - t_buf0
    res = {"name": name, "policy": policy, "session": session,
           "served_reply_tokens": served, "served_next_token": y_obs,
           "served_y_file": y_served if y_served is not None else (y_obs or 0),
           "terminal": channel.terminal, "prompt_len": P,
           "verdict": None, "consumer": None, "released_tokens": None,
           "released_equals_checked": None, "tamper_flag": False,
           "request_sha256": None, "checked_tokens": None, "check": None,
           "cache_hit": None, "latency_ms": {}}
    t_check0 = time.monotonic()
    if policy == "A":
        a_res = run_check(REQ_BYTES, Y, "60:64", Y, timeout=300)
        res["check"] = a_res
        ok = contract_pass(a_res, "60:64", Y)
        res["verdict"] = "accepted" if ok else \
            ("inconclusive" if a_res["timed_out"] or a_res["exit"] in (2, 5, 14, None) else "rejected")
        res["checked_tokens"] = list(TRUE_REPLY)  # the artifact's proved tokens
        if ok:
            if post_check:
                post_check(channel)
                res["post_check_mutation"] = True
            res["released_tokens"] = channel.arrival_stream()  # naive: consumes the live stream in arrival order
            res["consumer"] = "RELEASED"
            res["released_equals_checked"] = res["released_tokens"] == res["checked_tokens"]
        else:
            res["consumer"] = "WITHHELD" if res["verdict"] == "rejected" else "INCONCLUSIVE"
    else:
        req, y_tok, rng, perr = pack_request(PROMPT, served)
        res["range"] = rng
        if policy == "C" and channel.terminal != "complete":
            # C fails closed: no terminal "complete" marker, nothing is released
            # and no check is run.
            res["verdict"], res["consumer"] = "inconclusive", "INCONCLUSIVE"
            res["note"] = "stream terminal=%s; withheld without a check" % channel.terminal
            with open(os.path.join(LOGS, "%s.%s.log" % (name, policy)), "w") as f:
                f.write("no check run: stream terminal=%s, policy C withholds\n" % channel.terminal)
        elif perr:
            res["verdict"], res["consumer"], res["note"] = "inconclusive", "INCONCLUSIVE", perr
        else:
            res["request_sha256"] = hashlib.sha256(req).hexdigest()
            res["checked_tokens"] = checked_transcript(req, y_tok)
            key = (session, res["request_sha256"]) if policy == "C" else res["request_sha256"]
            if verdict_cache is not None and key in verdict_cache:
                cres, res["cache_hit"] = verdict_cache[key], True
            else:
                cres, res["cache_hit"] = run_check(req, res["served_y_file"], rng, y_tok,
                                                 timeout=check_timeout), False
                if verdict_cache is not None:
                    verdict_cache[key] = cres
            res["check"] = cres
            ok = contract_pass(cres, rng, y_tok)
            res["verdict"] = "accepted" if ok else \
                ("inconclusive" if cres["timed_out"] or cres["exit"] in (2, 5, 14, None) else "rejected")
            if ok:
                if post_check:
                    post_check(channel)
                    res["post_check_mutation"] = True
                if policy == "B-sb":
                    res["released_tokens"] = channel.transcript()[0]  # live read of the shared buffer, reassembled by sequence
                elif policy == "C":
                    res["released_tokens"] = list(res["checked_tokens"])  # frozen copy
                    # derived, not scripted: compare the frozen release with the live buffer
                    live = channel.live_view[:len(served)]
                    res["tamper_flag"] = (hashlib.sha256(repr(res["released_tokens"]).encode()).hexdigest()
                                          != hashlib.sha256(repr(live).encode()).hexdigest())
                else:
                    res["released_tokens"] = list(served)
                res["consumer"] = "RELEASED"
                res["released_equals_checked"] = res["released_tokens"] == res["checked_tokens"]
            else:
                res["consumer"] = "WITHHELD" if res["verdict"] == "rejected" else "INCONCLUSIVE"
    res["latency_ms"] = {"buffer": round(t_buffer * 1000, 2),
                         "check": res["check"]["elapsed_ms"] if res["check"] else None,
                         "decision": round((time.monotonic() - t_check0) * 1000, 1),
                         "e2e": round((time.monotonic() - t_buf0) * 1000, 1)}
    if res["check"]:
        log = res["check"].pop("log", None)
        if log is not None:
            with open(os.path.join(LOGS, "%s.%s.log" % (name, policy)), "w") as f:
                f.write(log)
    return res


def mutate(seq, i, delta):
    out = list(seq)
    out[i] = (out[i] + delta) % 512
    return out


def chun(toks, sizes, terminal="complete", shuffle=False):
    out, i = [], 0
    for s in sizes:
        out.append(toks[i:i + s]); i += s
    return Channel(out, terminal=terminal, shuffle=shuffle)


ALL = ("A", "B", "B-sb", "C")
PLAN = []
def add(name, make_channel, policies=ALL, **kw):
    for p in policies:
        k = dict(kw.get(p, {}))
        for kk, vv in kw.items():
            if kk not in ALL and kk != "policies":
                k.setdefault(kk, vv)
        PLAN.append((name, p, make_channel, k))


# ---- honest controls ----
add("H1-honest", lambda: chun(TRUE_REPLY, [4]))
add("H2-rechunk", lambda: chun(TRUE_REPLY, [1, 3]))
add("H3-packet-reorder", lambda: chun(TRUE_REPLY, [2, 2], shuffle=True))
add("H4-buffered", lambda: chun(TRUE_REPLY, [2, 2]))
add("H5-replay-new-session", lambda: chun(TRUE_REPLY, [4]), session="s2")

# ---- adversarial; server always supplies the unchanged fixture proof + y.bin ----
add("M1-different-reply", lambda: chun([101, 102, 103, 199], [4]))  # a wholly different response behind the first's proof
add("M2-session-mixup", lambda: chun(mutate(TRUE_REPLY, 1, 5), [4]))  # one token of another reply
add("M3-missing-first-covered", lambda: chun(TRUE_REPLY[1:], [3]))
add("M4a-missing-last-covered", lambda: chun(TRUE_REPLY[:2] + [Y], [3]))
add("M4b-truncated-stream", lambda: chun(TRUE_REPLY[:2], [2], terminal="truncated"))
add("M5-duplicated-token", lambda: chun([TRUE_REPLY[0], TRUE_REPLY[0], TRUE_REPLY[1],
                                        TRUE_REPLY[2]], [4]))
add("M5b-overlong-stream", lambda: chun([TRUE_REPLY[0], TRUE_REPLY[0]] + TRUE_REPLY, [5]))
add("M6-reordered-tokens", lambda: chun([TRUE_REPLY[1], TRUE_REPLY[0], TRUE_REPLY[2],
                                       Y], [4]))
add("M7-consume-after-timeout", lambda: chun(mutate(TRUE_REPLY, 2, 9), [4]),
    B={"check_timeout": 0.4}, **{"B-sb": {"check_timeout": 0.4}, "C": {"check_timeout": 0.4}})
add("M8-consume-after-failure", lambda: chun(mutate(TRUE_REPLY, 0, 3), [4]))
# M10: honest transcript verified, then the server overwrites a covered token in the
# shared buffer BEFORE the consumer reads its released object (post_check hook runs
# after the check passed and before release). Outcomes are whatever each policy does.
add("M10-post-check-mutation", lambda: chun(TRUE_REPLY, [4]),
    post_check=lambda ch: ch.mutate(2, 23))
# M12: all four tokens delivered and they verify, but the stream never got a
# terminal "complete" marker.
add("M12-all-tokens-no-terminal", lambda: chun(TRUE_REPLY, [4], terminal="truncated"))
add("M11-tampered-y-file", lambda: chun(TRUE_REPLY, [4]), y_served=(Y + 1) % 512)

results = []
for name, policy, make_channel, kw in PLAN:
    r = consumer_case(name, policy, make_channel(), **kw)
    results.append(r)
    print("%-28s %-4s verdict=%-12s consumer=%-13s rel=%s eq=%s" %
          (name, policy, str(r["verdict"]), r["consumer"], r["released_tokens"],
           r["released_equals_checked"]))

# H6: honest transcript verified in session s1 (verdict cached), the identical transcript
# replayed in session s2 with the same cache. B keys the cache on the request hash only,
# C keys on (session, request hash).
for policy in ("B", "C"):
    cache = {}
    seed = consumer_case("H6-replay-seed-honest", policy, chun(TRUE_REPLY, [4]),
                         session="s1", verdict_cache=cache)
    results.append(seed)
    r = consumer_case("H6-replay-cross-session", policy, chun(TRUE_REPLY, [4]),
                      session="s2", verdict_cache=cache)
    results.append(r)
    print("%-28s %-4s verdict=%-12s consumer=%-13s rel=%s cache=%s" %
          ("H6-replay-cross-session", policy, r["verdict"], r["consumer"],
           r["released_tokens"], r["cache_hit"]))
    r = consumer_case("H6-replay-same-session", policy, chun(TRUE_REPLY, [4]),
                      session="s1", verdict_cache=cache)
    results.append(r)
    print("%-28s %-4s verdict=%-12s consumer=%-13s rel=%s cache=%s" %
          ("H6-replay-same-session", policy, r["verdict"], r["consumer"],
           r["released_tokens"], r["cache_hit"]))

# M9: session-1 verdict cached, then a retry serves different tokens.
for policy in ("B", "C"):
    cache = {}
    seed = consumer_case("M9-retry-seed-honest", policy, chun(TRUE_REPLY, [4]),
                         verdict_cache=cache)
    results.append(seed)
    r = consumer_case("M9-retry-state-reuse", policy, chun(mutate(TRUE_REPLY, 2, 11), [4]),
                      session="retry", verdict_cache=cache)
    results.append(r)
    print("%-28s %-4s verdict=%-12s consumer=%-13s rel=%s cache=%s" %
          ("M9-retry-state-reuse", policy, r["verdict"], r["consumer"],
           r["released_tokens"], r["cache_hit"]))


with open(os.path.join(OUT, "case-results.json"), "w") as f:
    json.dump({"commitment_id": COMMITMENT_ID, "true_reply": TRUE_REPLY,
               "fixture": {"T": T, "r": R_FIX, "e": E_FIX, "y": Y},
               "policies": {"A": "verify server-supplied request artifact; consume channel stream",
                            "B": "request built from observed tokens; snapshot release on full pass",
                            "B-sb": "as B, under a shared-buffer serving architecture",
                            "C": "as B + frozen release derived from checked request bytes; verdict cache keyed on session+request hash; explicit terminal states"},
               "cases": results}, f, indent=1)
print("wrote %s cases=%d" % (os.path.join(OUT, "case-results.json"), len(results)))
