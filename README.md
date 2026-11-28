# flashprove-consumer-repro

**Did the consumer receive the reply that was proved?**
Independent reproduction + consumer-boundary fault-injection experiment around
FlashProve at the reviewed commit `9e2bdd8ff5bf9c62f18263d7dac189b0400b260c`.
Local research artifact for review — not a production service.

## One reproducible command

```sh
bash run_all.sh
```

Prerequisites (host): Docker Desktop (or a docker daemon) running and a one-time
`docker pull gcc:14`. Nothing is installed on the host; everything runs as a
non-root uid inside an ephemeral `gcc:14` container with this directory mounted
at `/work`. ~2 GB disk for the image + build, ~5 minutes total on a laptop.

The script: verifies `examples/accepted-proof/SHA256SUMS`, builds `bin/cp_verify`
via the unmodified upstream `verifier/build.sh`, runs the direct verifier and
`integrations/check_proof.py` honest passes, then runs the 72-run case matrix
through the real checker and regenerates the summary.

## Layout

- `repo/` — snapshot of the pinned checkout (actual SHA `9e2bdd8f…b260c`;
  `.git` metadata removed for portability — recreate a real clone with
  `git clone https://github.com/anthropics/FlashProve repo && git -C repo checkout 9e2bdd8ff5bf9c62f18263d7dac189b0400b260c`)
- `logs/` — unedited build/verifier/checker logs (`build.log`,
  `verify-accepted.log`, `check-proof-accepted.log`, `checksums.log`)
- `results/case-results.json` — machine-readable canonical record per case
  (served tokens, checked tokens, verdict class, consumer decision, latencies,
  peak RSS)
- `results/cases/*.log` — unedited `check_proof.py`/`cp_verify` output per run
- `results/summary.json` — script-generated counts/latency/memory
- `harness/consumer_experiment.py` — the case matrix (local channel + 4 consumer
  policies, real checker only)
- `harness/summarize.py` — summary generator
- `tests/test_results.py` — expectation checks over the recorded matrix
  (`python3 tests/test_results.py`)
- `MANIFEST.md` — environment/pin/checksum manifest
- `upstream-coverage.md` — what the pinned upstream already covers vs the
  consumer boundary exercised here
- `threat-model.md` — actors, trust assumptions, boundary model
- `WRITEUP.md` — measured write-up (reproduction vs application policy vs the
  one new demonstrated case)

## Headline result (measured)

Honest fixture verifies end-to-end (exit 0, `YES`, `result: outcome=verified`).
Naive app that verifies a server-supplied artifact but consumes the channel
stream released unproved tokens in **11/12** adversarial cases. The
upstream-faithful strong baseline (request built from observed tokens +
contract-checked release) rejected or held **every** tested mismatch with
**0 false accepts / 0 false rejects**; the only measured residual was a
post-check mutation under a shared-buffer serving architecture, which the
frozen-release extension prevented while flagging the tamper.
