# For agents working in this repo

Independent reproduction + consumer-boundary fault-injection experiment around
FlashProve @ `9e2bdd8ff5bf9c62f18263d7dac189b0400b260c`. Local research
artifact — not a production service.

## One command

```sh
bash run_all.sh
```

Needs Docker (or any docker daemon) + a one-time `docker pull gcc:14`. Runs as a
non-root uid in an ephemeral container; host untouched. ~5 min. Afterwards:
`python3 tests/test_results.py` checks every expectation over the matrix.

## Hard rules

- **Never fabricate a verifier result.** A pass means: `cp_verify` exit 0 with
  last line `YES`, *or* `check_proof.py` exit 0 with a `result:` line carrying
  `outcome=verified`/`within-limits` and matching fields. Parse each contract —
  never grep loosely for `YES`. A timeout, crash or error is
  inconclusive/rejected, never a security rejection.
- **Never edit fixture, proof or request bytes** to change a result. Mutations
  in the harness are explicit, recorded case operations.
- **The pinned commitment is fixed test setup** (`79a5a2bc…2183` in
  `MANIFEST.md`). Never accept one supplied by a serving path.
- **`repo/` is upstream FlashProve**, a content snapshot of the pinned commit.
  `repo/AGENTS.md` is upstream's own agent guide — it governs work *inside*
  `repo/` only (notably: no root, no editing sources to change results, run
  tests in another checkout since they overwrite `bin/`).
- No publishing, upstream PRs or outreach without the owner's review.

## Layout

`run_all.sh` — reproduce everything · `harness/` — case matrix + summary
generator · `results/` — canonical record (`case-results.json`, `summary.json`,
`cases/*.log`) · `logs/` — unedited build/verifier logs · `tests/` —
expectation checks · `site/` — write-up + metadata for the research page ·
`MANIFEST.md`, `threat-model.md`, `upstream-coverage.md`, `WRITEUP.md`,
`RUNLOG.md` — the record.

## Facts to not re-derive

proof = 4,145,300 bytes · request = 64 tokens, r=60 e=64 · covered = tokens
61..63 + next token 199 · proved reply = `[336, 473, 346, 199]` · policy =
exact-match · `e2e` honest check ~1.2 s.
