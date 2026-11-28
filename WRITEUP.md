# Did the consumer get the reply that was proved?

A local reproduction + consumer-boundary fault-injection experiment around
FlashProve @ `9e2bdd8ff5bf9c62f18263d7dac189b0400b260c`. All verdicts below are
from the real `cp_verify` (built from the pinned sources in a `gcc:14`
container) and the real `integrations/check_proof.py` on the unchanged
`examples/accepted-proof` fixture. No mock verifier, no invented prover.

## 1. Reproduction (Gate 1)

- Fixture checksums: all 9 artifacts verify (`SHA256SUMS`, `logs/checksums.log`).
- Build: `verifier/build.sh` → exit 0 in 55 s,
  `build=93afdaf592393a54ebd17b681d1c03295eb883f0161ff0e6ab872a3b39939595`.
  Built with g++ 14.4.0 on Debian trixie aarch64 (the host Mac cannot run the
  pinned build: no g++, no GNU coreutils/findutils — see MANIFEST.md; a Docker
  container was used with approval).
- Direct verifier: exit 0, last line `YES`, 1.06 s.
  `covered: r=60 e=64 T=64 … tokens=61..63 y=yes next-token=no policy=exact-match`;
  `commitment: 49 closeness rounds … taken as given`;
  `proof of work: up to 32 bits counted in 38 rounds; … 128.00 … 96.23`;
  `result-v1 status=0 claim=exact-match id=79a5…2183 …`.
- `check_proof.py`: exit 0, `result: outcome=verified … range=60:64
  checked_tokens=3 end_token=not_checked claim=exact-match next_token=199
  request_tokens=64 record=1 work=32`, last line `check_proof: verified: exact
  match: …`, 1.31 s.

Honest pass established before any adversarial case.

## 2. What the proof is and is not about (fixture facts)

`example.req` = 64 tokens + r=60/e=64; prompt = tokens 0–60; checked = tokens
61,62,63 = `[336, 473, 346]` + next token `199` in `example.y`. Policy
exact-match, `--end-token none` — the fixture has no EOS semantics; completion
is fixture-declared only.

## 3. Case matrix — measured results (72 runs, 19 distinct cases)

Policies: A naive (verify server-supplied artifact, consume channel stream);
B strong baseline (request built from observed tokens, snapshot release on full
contract pass); B-sb (B under shared-buffer serving architecture); C candidate
extension (frozen release derived from checked request bytes + terminal states).

| Policy | runs | accepted | rejected | inconclusive | false accepts | false rejects |
|---|---|---|---|---|---|---|
| A | 17 | 17 | 0 | 0 | **11 / 12 adversarial** | 0 |
| B | 19 | 7 | 10 | 2 | **0** | 0 |
| B-sb | 17 | 6 | 9 | 2 | **1** (M10) | 0 |
| C | 19 | 7 | 10 | 2 | **0** | 0 |

Denominators: 5 honest controls (H1–H5), 12 adversarial runs per policy
(M1–M8, M5b, M10, M11), plus a seeded retry pair (M9) for B and C only.
Raw per-case data: `results/case-results.json`; machine summary:
`results/summary.json`; unedited per-case checker logs: `results/cases/*.log`.

### Honest controls — all released `[336,473,346,199]` under every policy

H1 unchanged; H2 different chunking; H3 out-of-order packets reassembled by
sequence index (semantic transcript identical); H4 buffering; H5 identical
request in a new session (documented replay validity — a proof of the same
request verifies again by design).

### Adversarial cases

| Case | A (naive) | B / C | What happened |
|---|---|---|---|
| M1 different reply `[101,102,103,199]` | RELEASED unproved | rejected `NO: proof-refused` | request built from observed tokens ≠ proven request |
| M2 session mixup (1 token changed) | RELEASED `[336,478,…]` | rejected | same |
| M3 missing first covered token | RELEASED `[473,346,199]` | rejected | served 3 tokens → e=63 request differs |
| M4a missing last covered token | RELEASED `[336,473,199]` | rejected | same |
| M4b truncated stream (no next token) | RELEASED `[336,473]` | rejected | terminal=truncated recorded; never "verified-complete" |
| M5 duplicated token | RELEASED `[336,336,473,346]` | rejected | semantic duplication changes the request |
| M5b overlong stream (5 tokens) | RELEASED 5 tokens | **inconclusive** | cannot even form a fixture-window request → fail-closed |
| M6 reordered tokens | RELEASED `[473,336,346,199]` | rejected | semantic reorder ≠ packet reorder (H3 passed) |
| M7 consume after check timeout (SIGKILL @400 ms) | RELEASED mutated | **inconclusive** → withheld | a killed check is no verdict |
| M8 consume after verification failure | RELEASED mutated | withheld | rejection is terminal |
| M11 tampered response y.bin (200 vs 199) | released (tokens happened to match) | rejected | `check_proof` rejects "the response is about another next token than the 199 that you expect" — caught at the script layer |
| M9 retry state reuse (cache keyed on request hash) | — | rejected | mutated retry → different request hash → fresh check → `NO:` |
| M10 post-check mutation of released payload | RELEASED mutated `[…,23,199]` | B: released proved tokens (snapshot) / C: proved tokens + tamper flag | **B-sb released the mutated `[…,23,199]`** — the one measured hole in an otherwise-strong baseline |

### The one demonstrated extension case

Under a **shared-buffer serving architecture** (B-sb: the consumer's reply
object is a live view the server can still write), a post-check mutation made
the consumer receive a token that was not proved — the only false accept in
the matrix outside the deliberately-naive A. The frozen release in C released
the proved tokens and flagged the tamper. Under B's snapshot release the same
case is already benign — so C's demonstrated delta over B is confined to that
architecture plus the explicit RELEASED/WITHHELD/INCONCLUSIVE terminal states
and session/request-hash binding. No added signature can make an
operator-generated transcript true; none was added.

## 4. Measurements

- Checker latency (69 real runs): min 321 ms (the killed run), **median 1156
  ms**, max 1342 ms — the verifier's own ~1.1–1.3 s plus script overhead.
- End-to-end release latency: median ~805 ms (includes inconclusive runs with
  no verifier call; honest-path ≈ verifier latency + negligible buffer/decision).
- Stream buffering/reassembly: <1 ms per case (local channel).
- Peak child RSS across all checker runs: **162,036 KB** (per-child `wait4`
  `rusage.ru_maxrss`, Linux KB — the named method used).

## 5. Negative findings and limits of this experiment

- **B already handles every tested well-formed mismatch.** The only measured
  consumer-level hole outside naive A is the shared-buffer post-check mutation
  (B-sb). This is a valid reproduction result, not a claimed upstream
  vulnerability: upstream documents the requirement (verifying.md point 2) and
  leaves enforcement to the application.
- M11 under A released tokens that happened to equal the proved ones — the
  verdict semantics still differ (A never compares the response's y file).
- Unrun: A and B-sb under the M9 retry pair (mechanism already shown by M1/M2);
  clipped-gap policy (the fixture is exact-match); the full-size example;
  `e = T` edge (`r = T-1`); a graceful `NOT CHECKED` (exit 5) run — the timeout
  case used SIGKILL at 400 ms; proof-replay of a literal response object
  (session replay of an identical transcript was run instead).
- Timeout/kill/error outcomes are classified inconclusive — never a "successful
  security rejection" and never a release.
- Nothing here says `cp_verify` is proved or audited; the Lean soundness
  theorem covers the Lean verifier at full size, not this C++ binary, and the
  fixture's small parameter file rests on counted proof of work and a theorem
  taken as given (upstream's own words, repeated on every pass line).
- The experiment does not test a client-machine compromise, a prover
  compromise, or proof forgery; it uses one stored proof and a local channel.

## 6. Answer to the title question

For the honest path: yes — the consumer received exactly `[336,473,346,199]`,
the tokens the real verifier proved under the pinned commitment, under every
policy that binds the release to the checked request. For a consumer that
trades on the verifier's YES without that binding (policy A): **no** — in 11
of 12 adversarial runs it received a stream that was not proved while the
check still passed. The upstream strong client (B) prevents all of these; the
immutable-handoff extension (C) additionally survives the shared-buffer
post-check mutation and makes inconclusive outcomes unreleasable by
construction.
