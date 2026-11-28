#!/usr/bin/env bash
# Reproduce the whole experiment locally.
# Host prerequisite: Docker Desktop (or any docker daemon) running, and the
# image gcc:14 pulled once (docker pull gcc:14). Nothing is installed on the
# host. All builds/runs happen as uid 501 inside an ephemeral container with
# this directory bind-mounted at /work.
set -euo pipefail
cd "$(dirname "$0")"
IMG=gcc:14
RUN="docker run --rm --user 501:20 -v $PWD:/work -w /work/repo $IMG"

docker info >/dev/null || { echo "docker daemon is not running"; exit 1; }
docker image inspect "$IMG" >/dev/null || { echo "run once: docker pull $IMG"; exit 1; }
[ -f repo/verifier/build.sh ] || { echo "expected the pinned checkout in ./repo"; exit 1; }

# 1. fixture checksums (Gate 1)
$RUN sh -c 'cd examples/accepted-proof && sha256sum -c SHA256SUMS' | tee logs/checksums.log

# 2. build the verifier if missing (Gate 1) — upstream build process, unmodified
if [ ! -x repo/bin/cp_verify ]; then
  $RUN bash -c 'verifier/build.sh 2>&1' | tee logs/build.log
fi

# 3. direct verifier + integration checker honest pass (Gate 1)
ID=$(cat repo/examples/accepted-proof/ID.txt)
$RUN bin/cp_verify examples/accepted-proof/config examples/accepted-proof/ivk \
  examples/accepted-proof/example.req examples/accepted-proof/example.y \
  examples/accepted-proof/example.proof -id "$ID" > logs/verify-accepted.log 2>&1
echo "direct verifier exit=$? last=$(tail -1 logs/verify-accepted.log)"

$RUN python3 integrations/check_proof.py examples/accepted-proof/example.proof \
  examples/accepted-proof/example.req --public-key-dir examples/accepted-proof/ivk \
  --parameter-file examples/accepted-proof/config/policy.txt \
  --scales-file examples/accepted-proof/config/KL.bin --commitment-id "$ID" \
  --range 60:64 --next-token 199 --end-token none > logs/check-proof-accepted.log 2>&1
echo "check_proof exit=$? last=$(tail -1 logs/check-proof-accepted.log | cut -c1-60)"

# 4. case matrix (Gate 3) + summary
$RUN python3 /work/harness/consumer_experiment.py /work/results
python3 harness/summarize.py results/case-results.json results/summary.json
echo "done. results/case-results.json, results/summary.json, logs/, results/cases/"
