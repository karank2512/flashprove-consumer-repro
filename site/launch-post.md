# Launch post draft (not posted)

a proof of inference can verify perfectly and the user can still read a different reply. i ran a
consumer-boundary experiment around FlashProve (@9e2bdd8): real 4.1mb fixture proof, real verifier,
19 cases, 72 runs.

the naive integration — verify the server's request artifact, render the served stream — released
unproved tokens in 11 of 12 adversarial runs. substitutions, truncations, reorderings, all while the
check said YES.

the upstream-faithful pattern (request rebuilt from observed tokens, release only on a verified
verdict) held at 0 false accepts: ten real NO: proof-refused verdicts, honest rechunking untouched.
the one residual: if the "verified reply" is a live buffer the server can still write, a post-check
mutation slips through — closed by releasing a frozen snapshot of the checked bytes.

not an upstream vulnerability; the gap is in consumer code the proof system doesn't ship. code, logs
and the case record: https://github.com/karank2512/flashprove-consumer-repro
