# Environment / pin / checksum manifest

## Source pin

- Repository: https://github.com/anthropics/FlashProve
- Reviewed commit requested: `9e2bdd8ff5bf9c62f18263d7dac189b0400b260c`
- **Actual checked-out SHA: `9e2bdd8ff5bf9c62f18263d7dac189b0400b260c`** (verified with
  `git rev-parse HEAD`; `git log -1`: "Initial public release (FlashProve 0.16.0-rc.26)",
  2026-10-30). No dependency changes; nothing upstream was edited.
- Checkout: `repo/` inside this project directory (isolated; no existing project touched).

## Host

- macOS 27.2.1 (Darwin 27.2.0), arm64 (Mac14,7, Apple silicon), 8 cores, 8 GiB RAM.
- Host has **no g++** (Apple clang 21.0.0 only) and **no GNU coreutils/findutils** —
  the pinned `verifier/build.sh` cannot run on the host (`stat -c`, `find -uid`,
  `readlink -z`, `mv -fT`, `mktemp -d --` are GNU-only). This is a documented build
  prerequisite gap, worked around with the already-installed Docker Desktop below —
  per user approval; nothing was installed on the host.
- Docker Desktop client/server 28.3.3. Daemon VM: linux aarch64, 8 CPUs, ~4.1 GiB.

## Build environment (container, ephemeral)

- Image: `docker.io/library/gcc:14`
- Image digest: `gcc@sha256:6afe6f6b109bb84ff37dd4dc3ceee69cb617a2a99083cafff96d1efd62fb0b6d`
- OS: Debian GNU/Linux 13 (trixie); g++ 14.4.0; GNU coreutils/findutils; Python 3.13.5.
- All runs: `docker run --rm --user 501:20 -v $PWD:/work -w /work/repo gcc:14 ...`
  (non-root inside the container; host files remain owned by the normal user).
- Note: g++ 14.4.0, not the 13.x upstream used for its own runs. Compile emitted
  three `-Wdangling-reference` warnings in `blocks/frame/lin_frame.h:176` (warnings
  only, build exit 0). Recorded in `logs/build.log`.

## Build

- Command: `verifier/build.sh` (unmodified, inside container).
- Result: exit 0, `THE VERIFIER IS BUILT: /work/repo/bin/cp_verify`, elapsed 55 s.
- Source digest printed by the build: `build=93afdaf592393a54ebd17b681d1c03295eb883f0161ff0e6ab872a3b39939595 dw=8`
- `bin/cp_verify`: 2,445,352 bytes, aarch64 ELF (host cannot execute it; runs in container only).

## Fixture artifacts (examples/accepted-proof)

- `sha256sum -c SHA256SUMS`: **all 9 files OK** (log: `logs/checksums.log`):
  - `example.proof` 4,145,300 B `5ed47fd1...`
  - `example.req` 264 B (64 tokens + r=60 + e=64, 32-bit LE) `ce700974...`
  - `example.y` 4 B = token **199** `add7f2a4...`
  - `ID.txt` = commitment `79a5a2bc7a469b40df73dedf40abeb740671e8ae8077738bd3743897aeb22183`
  - `config/{policy.txt,KL.bin,layout.txt}`, `ivk/{key.bin,leaf/0.bin}` all OK.
- Expected coverage (fixed before tests, from the pinned manifest):
  range **60:64**, checked positions **61..63**, next token **199**, policy **exact-match**,
  `--end-token none` (fixture has no EOS semantics).

## Gate-1 runs (unedited logs in logs/)

| Run | Command (in container) | Exit | Last line / verdict | Elapsed |
|---|---|---|---|---|
| build | `verifier/build.sh` | 0 | `THE VERIFIER IS BUILT: ...` | 55 s |
| direct | `bin/cp_verify config ivk example.req example.y example.proof -id 79a5…2183` | 0 | `YES` | 1.06 s |
| checker | `python3 integrations/check_proof.py … --range 60:64 --next-token 199 --end-token none` | 0 | `check_proof: verified: exact match: …` | 1.31 s |

Key `covered:` line (direct run): `r=60 e=64 T=64 … tokens=61..63 y=yes
next-token=no policy=exact-match`; `result-v1 … claim=exact-match id=79a5…
bits=128 work=32 work-rounds=38 least-round=128.00 least-round-without-work=96.23
commitment-assumed-rounds=49 record=1 … build=93afdaf5…`.

## Execution limits

- Verifier/checker calls run under `timeout` (300 s in the harness; 600 s cap
  used for the manual build/check). Container memory ~4.1 GiB; build needed ~1.6 GiB.
- Peak child RSS observed across all checker runs: **162,036 KB** (method: per-child
  `wait4` `rusage.ru_maxrss`, Linux KB).
