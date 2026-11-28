# Upstream coverage map — FlashProve @ 9e2bdd8ff5bf9c62f18263d7dac189b0400b260c

Purpose: map every case proposed for this experiment to what the pinned upstream
already checks, documents or tests, so nothing here is claimed as new that is not.

Sources read in full: `docs/verifying.md`, `integrations/README.md`,
`integrations/LIMITS.md`, `integrations/check_proof.py` (head + contract),
`integrations/ask_and_check.py` (client flow), `verifier/build.sh`,
`examples/accepted-proof/README.md` + `SHA256SUMS`,
`integrations/tests/test_with_cp_verify.py`,
`integrations/tests/test_false_files_with_cp_verify.py`,
test names of `test_check_proof.py`, `test_ask_and_check.py`.

## Already covered by upstream at this pin — do not re-claim

| Experiment case | Upstream coverage | Where |
|---|---|---|
| Proof bound to whole request file (all T tokens + r + e); any token change rejected | Real-verifier tests: "a token of the prompt", "a checked token", range-start/end changes → `NO:` | `test_false_files_with_cp_verify.py` REJECTED_CASES |
| Next-token substitution | "the caller expects another next token" rejected by script; "the next token, in the response and in the call" rejected by cp_verify | same file |
| Wrong commitment ID | "the caller gives another commitment ID" → rejected | same file |
| Altered proof bytes (header/middle/last/short/long) | six cases → rejected | same file; also `examples/rejected-proofs/` |
| Mixed commitments (key/leaf/proof of another commitment) | four cases → rejected | same file |
| Request file built from client's own observed tokens | `ask_and_check.py` builds `request.bin` from `served["reply_token_ids"]`; fd-passed to checker | `ask_and_check.py` run()/check() |
| Swap of the request file between write and check | fd-passing test | `test_ask_and_check.py::test_check_script_gets_the_right_request_even_if_request_bin_is_swapped` |
| Caller must build request from own prompt+reply; tokens before range unchecked | documented requirement, point 2 of acceptance rule | `docs/verifying.md` "When to accept" #2 |
| "Whatever uses the reply after the check gets exactly the prompt and reply tokens you put in the request file" | documented requirement — stated, not enforced by a mechanism | `docs/verifying.md` point 2 |
| Stored-state mismatch on retry/resume | `load_served` rejects a stored reply whose prompt/options differ → error | `ask_and_check.py`; `test_resume_after_a_rejection_checks_again` |
| End-token rule (early EOS, missing EOS, length-limit stop) | `breaks_end_token_rule` + checker `--end-token` | `ask_and_check.py`; `test_rejects_reply_that_breaks_the_end_token_rule`; README exit codes |
| Verdict contract parsing (exit 0 alone insufficient; `result:` fields must match caller values) | `why_no_result` in client; README "Exit codes" program contract | `ask_and_check.py`; `test_exit_code_and_result_line_must_agree` |
| Inconclusive outcomes (timeout/killed verifier, NOT CHECKED, no-proof) classified, never a pass | exit-code table; middleware hold/wipe on NO | `docs/verifying.md` exit codes; `integrations/LIMITS.md` |
| Server-side batch check before release + hold on rejection | middleware `job_state`, hold file, wipe | `proof_middleware.py`; `test_the_middleware_holds_back_a_proof_that_cp_verify_rejects` (real cp_verify) |
| `--end-token none` does not prove natural completion | documented | `integrations/README.md` "A reply of your own" |
| Proof replay for identical request is valid (no freshness) | documented: "A valid proof verifies for anyone who holds the same request file, ID and configuration" | `docs/verifying.md` "What an accepted proof does not tell you" |
| Small fixture has arbitrary tokens, no EOS semantics | documented | `examples/accepted-proof/README.md` |

## What is NOT covered upstream — the actual consumer boundary

Upstream verifies proof↔request↔ID and *documents* that the consumer must get the
request-file tokens, but ships no mechanism or test that binds the object a
downstream consumer finally receives to the bytes that were checked:

1. No upstream artifact defines a "verified transcript" object released to a
   consumer. `ask_and_check.py` prints the reply *text* early, explicitly labeled
   unchecked (`run()`, "reply (the server's text, unchecked)"), and prints
   checked token IDs only under `--show-checked`. The binding between observed
   stream → request bytes → released reply is left to the caller.
2. No test exercises a consumer consuming a token stream that differs from the
   request bytes after a pass (substitution/mixup at the serving boundary).
3. No fail-closed *consumer* state is defined for inconclusive outcomes
   (timeout, killed check): exit codes are documented for the *checker*, not for
   a consumer that must decide to release or withhold a reply object.
4. No immutable handoff: nothing upstream prevents the released consumer payload
   from being mutated after the check where the serving path shares/controls the
   buffer the consumer later reads (zero-copy-style architecture).

## Candidate extension selected (only if Gate 1 holds)

C: a release gate that (a) releases a frozen transcript object derived from the
*checked request bytes* (positions r+1..e in-window + y when e==T), not re-read
from the serving channel; (b) binds the release to (session id, request
SHA-256, parsed result fields); (c) exposes explicit terminal states
RELEASED / WITHHELD / INCONCLUSIVE so timeout/error/kill can never release.

Demonstrable delta over the strong baseline B: the post-check mutation case
(shared-buffer architecture) and stale-verdict reuse across sessions. All other
cases are already handled by B — the write-up must say so.
