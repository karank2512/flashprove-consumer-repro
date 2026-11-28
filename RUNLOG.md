# RUNLOG

Lane: flashprove-consumer-repro (2026-11-28). Independent reproduction and
consumer-boundary fault-injection experiment around FlashProve @9e2bdd8ff5bf9c62f18263d7dac189b0400b260c.
Times NZDT.

## 2026-11-28, morning
- Environment check: macOS 27.2.1 arm64, Apple clang 21, no g++, no GNU
  coreutils/findutils; the pinned `verifier/build.sh` cannot run natively
  (`stat -c`, `find -uid`, `mv -fT`, `readlink -z` all GNU-only).
- Docker Desktop already installed; daemon started. No cached image had
  g++ ≥13. Approved path: pull `gcc:14` (digest
  `sha256:6afe6f6b…0b6d`, g++ 14.4.0, Debian trixie). Runs as `--user 501:20`,
  project dir mounted at `/work`, host untouched.
- Cloned upstream into `repo/`, recorded actual SHA `9e2bdd8f…b260c`.

## 2026-11-28, gate 1 (real proof reproduction)
- All 9 fixture SHA256SUMS verified OK (`logs/checksums.log`).
- `verifier/build.sh`: exit 0 in 55 s, `build=93afdaf5…9595`. Only
  `-Wdangling-reference` warnings under g++ 14.4 (`logs/build.log`).
- Direct `cp_verify`: exit 0, last line `YES`,
  `covered: r=60 e=64 tokens=61..63 y=yes`, ~1.06 s (`logs/verify-accepted.log`).
- `integrations/check_proof.py`: exit 0, `result: outcome=verified
  range=60:64 checked_tokens=3 next_token=199 request_tokens=64`, ~1.31 s
  (`logs/check-proof-accepted.log`).

## 2026-11-28, gate 2 (coverage audit)
- Read `docs/verifying.md`, `integrations/{README,LIMITS}.md`,
  `check_proof.py`, `ask_and_check.py`, `proof_middleware.py`, and the
  real-verifier test suite.
- Upstream at the pin already: rejects altered request/proof/commitment/next-
  token bytes through the real verifier; builds the request file from
  client-observed tokens; fd-passes it (swap-resistant); detects stored-state
  mismatches on resume; documents that the consumer must get exactly the
  request-file tokens.
- Gap: nothing binds the released consumer object to the checked bytes, and no
  fail-closed terminal-state discipline is modeled. Wrote
  `upstream-coverage.md`; extension C (frozen release + explicit states)
  justified on that seam.

## 2026-11-28 ~15:30, matrix run
- `harness/consumer_experiment.py`: local serving channel + 4 policies
  (A naive, B upstream-faithful, B-sb shared-buffer, C frozen release).
  Every check through the real `check_proof.py`/`cp_verify`; fixture proof
  byte-identical everywhere.
- 72 case-runs over 19 cases. Results: A 11/12 adversarial false accepts;
  B 0 FA / 0 FR (10 `NO: proof-refused`, 2 inconclusive); B-sb 1 FA (post-check
  buffer mutation); C 0 FA + tamper flagged. Honest twins all released the
  proved `[336, 473, 346, 199]`.
- Median check 1,156 ms; peak child RSS 162,036 KB (wait4 `ru_maxrss`).

## 2026-11-28 ~15:35-16:00, deliverables + push
- `MANIFEST.md`, `threat-model.md`, `upstream-coverage.md`, `WRITEUP.md`,
  `tests/test_results.py` (all expectations hold), `run_all.sh`, `README.md`.
- Trimmed ~350 MB of per-case fixture copies out of `results/` (request bytes
  regenerable from recorded data); results tree now ~370 KB + case logs.
- Initial commit `f1ce762` → private repo
  `github.com/karank2512/flashprove-consumer-repro` (30,958 files incl. the
  `repo/` content snapshot; upstream `.git` removed, pinned SHA in README).

## 2026-11-28, evening: repo restructure (receipts-style)
- Added `site/{writeup.md,meta.json,launch-post.md}`, `LICENSE` (MIT for the
  experiment's files; `repo/` stays upstream Apache-2.0), `AGENTS.md`,
  `docs/hero.svg`, `.gitignore`; rewrote `README.md` in hook-first style;
  removed leftover `results/tmp` scratch dirs (untracked, regenerable).
- Set repo description + topics via `gh repo edit`. Repo remains private
  pending review.

## 2026-11-28 evening, post-review repair
- Fixed the stale-row regression test (now checks every current row, requires a
  passing real check for each release, exact counts, and a self-test that
  corrupts rows), made M10 a real post-check mutation with a derived C tamper
  flag, made packet reordering real, gated C on the terminal marker, and keyed
  C's verdict cache on (session, request hash). Added cases H6 (cross-session and
  same-session replay) and M12 (all tokens, no terminal marker). H5 no longer
  shares a cache across policies.
- Re-ran the full matrix in the same gcc:14 container with the same built
  cp_verify: 82 runs, 23 cases, 74 real checker executions. Of the 72 original
  rows, 14 changed: H3/A (arrival order), M10/A and M10/B-sb tamper flag (now
  false, no guard), M4b/C (inconclusive by the terminal gate, no check run),
  H5/B-sb and H5/C (cache_hit true to false; H5 no longer uses a cache) and the
  session label on the eight M1 and M2 rows (s2 to s1, no effect). Everything
  else is identical.
- Median check 1,232 ms, peak child RSS 161,980 KB (wait4 `ru_maxrss`).
- After the review fixes, the policy description string for C in
  `results/case-results.json` was edited by hand to match the harness wording ("verdict
  cache keyed on session+request hash"). No row data was touched and the matrix
  was not re-run for that edit.
