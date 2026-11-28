# flashprove-consumer-repro

**The proof verified. The user still read a different reply, 11 times out of 13.**

![Case M10: the naive consumer releases a mutated token while cp_verify says YES](docs/hero.svg)

An independent reproduction and consumer-boundary fault-injection experiment around
[FlashProve](https://github.com/anthropics/FlashProve) at the reviewed commit
`9e2bdd8ff5bf9c62f18263d7dac189b0400b260c`. The real 4,145,300-byte fixture proof verifies end to
end through the real `cp_verify` / `check_proof.py`; a local serving channel plus four consumer
policies then measure whether the tokens a consumer actually receives are the tokens that were
proved. Local research artifact, not a production service, and **not a claim of an upstream
vulnerability**: upstream's own suite already rejects every request/proof/commitment mutation here.
The gap measured lives in consumer code upstream does not ship.

## Run it

```bash
git clone https://github.com/karank2512/flashprove-consumer-repro
cd flashprove-consumer-repro
docker pull gcc:14          # one-time
bash run_all.sh             # ~5 minutes
```

The script verifies the fixture checksums, builds `cp_verify` from the pinned upstream source in an
ephemeral container (non-root uid, host untouched), runs the honest verifier pass, executes the
82-run case matrix through the real checker, and regenerates `results/summary.json`.
`python3 tests/test_results.py` then checks the recorded expectations over the matrix, including a self-test that corrupts rows and requires the checks to fail.

## What I found

23 cases, 82 runs. Honest traffic (rechunking, packet reassembly, buffering, retry) ran beside an
adversarial twin each time: substitution, a token swapped in from another reply, missing/duplicated/reordered tokens,
consume-after-timeout, stale retry state, cross-session replay, missing terminal marker, post-check buffer mutation.

| | Result |
|---|---|
| Naive app (verify server artifact, consume channel stream): adversarial runs releasing unproved tokens | **11 / 13** |
| Upstream-faithful baseline (request built from observed tokens, release on verified verdict): false accepts | **0 / 23** |
| Real `NO: proof-refused` rejections under the baseline | 9 (+1 script-layer rejection, M11, and 2 inconclusive, both withheld) |
| Shared-buffer variant: false accepts | 1 (the post-check mutation) |
| Frozen release from checked bytes: false accepts | 0 (tamper flag derived by comparing the frozen release with the live buffer) |
| Honest twins | all released the proved `[336, 473, 346, 199]`, except H3 under naive A (arrival order) |
| Median checker latency / peak child RSS | 1,232 ms / ~162 MB |

A `YES` is about bytes, not about what you render. The naive failure needed no broken cryptography;
the checked bytes and the rendered bytes were simply different objects. The upstream pattern closed
every tested gap except one: if the "verified reply" is a live view into memory the serving side can
still write, a post-check mutation slips between check and render. Releasing a frozen snapshot of the
checked bytes closes that, and the comparison against the live buffer flags the tamper.

## Layout

- `repo/`: snapshot of the pinned upstream checkout (SHA `9e2bdd8f…b260c`; `.git` metadata removed
  for portability). Recreate a real clone with `git clone
  https://github.com/anthropics/FlashProve repo && git -C repo checkout
  9e2bdd8ff5bf9c62f18263d7dac189b0400b260c`. Upstream Apache-2.0, see `repo/LICENSE`.
- `harness/`: the case matrix and summary generator (local channel, 4 policies, real checker only)
- `results/`: canonical record: `case-results.json`, `summary.json`, unedited `cases/*.log`
- `logs/`: unedited build / verifier / checker / checksum logs
- `tests/test_results.py`: expectation checks over the recorded matrix
- `site/`: the write-up, page metadata and a launch-post draft for the research page
- `MANIFEST.md`: environment, pin and checksum manifest · `threat-model.md`: actors and trust
  assumptions · `upstream-coverage.md`: what the pin already covers vs the boundary exercised ·
  `WRITEUP.md`: the measured write-up · `RUNLOG.md`: the lane log

## Limits

All cases are fixed scripted inputs, and the M10 mutation is a synchronous hook called between check and release, not a concurrent race.

Fixture tokens are arbitrary integers; the experiment proves fixture-range completion, not natural
EOS. Everything ran on a laptop against a local harness: no live endpoint, no provider traffic, no
client-machine compromise. The build ran in a `gcc:14` container because macOS lacks the pinned
toolchain. Unrun cases (graceful `NOT CHECKED`, the `e = T` edge, the clipped-gap fixture, the
a/b-sb retry pair) are listed in `WRITEUP.md` §5.
