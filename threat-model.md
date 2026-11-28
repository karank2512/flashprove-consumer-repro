# Threat model: consumer-boundary experiment

## Question

Did the consumer receive the reply that was proved?

The FlashProve proof is bound to a *request file* (all T token words + r + e) and
a *token file* (y). The verifier never sees what the client sent or what the
consumer later uses. Between "the verifier said YES" and "the consumer rendered
the reply" there is a serving/application boundary this experiment probes.

## Actors and trust assumptions (stated, per the brief)

**Trusted (client side):**

- The client builds its own request file from the prompt it sent and the reply
  tokens it observed; the attacker cannot replace that request, the expected
  commitment ID (`79a5…2183`, taken from the pinned fixture manifest; test
  setup only, not evidence about any deployed model), the checker binary
  (`bin/cp_verify` built in this project), or the expected coverage (60:64,
  next-token 199, exact-match, end-token none).
- The integer model, parameter file, key/leaf files are exactly the fixture's.

**Attacker (serving path):**

- Controls the served token stream (content, chunking, ordering, truncation,
  duplication) and the response files presented for checking (proof bytes, y.bin).
- May serve a proof bound to one request while streaming tokens of another
  (session mixup), or mutate an already-delivered reply object after the check
  where the serving architecture shares that buffer with the consumer (B-sb).
- Cannot forge a proof for different request bytes: every tested change to the request
  file makes the real `cp_verify` print `NO:` (demonstrated, not assumed).

**Not in scope:** client-machine compromise (an attacker who can write the
client's request file, checker, or released object controls the outcome; stated
upstream as the client's own duty); prover/key compromise; forging proofs;
natural-language/EOS semantics (the fixture's tokens are arbitrary);
cryptographic proof of Lucid's or anyone's private runs.

## Boundary under test

```
server ──serves──> client channel (chunks) ──reassemble──> observed transcript
     │                                                    │ (canonical record)
     └── proof.bin, y.bin ──────────────> check_proof.py ──+── request file
                                          cp_verify        │   built locally
                                                           v
                                               consumer decision (release object)
```

Canonical record per case: the exact token sequence the client received
(`served_reply_tokens`, `served_next_token`), `prompt_len`, `terminal`
(complete/truncated), the request SHA-256, the checker's own verdict class
(accepted / rejected / inconclusive), and the final consumer decision
(RELEASED + tokens / WITHHELD / INCONCLUSIVE). Transport chunk boundaries do
not change the semantic transcript: reassembly is by sequence index.

## Consumer policies under test

- **A, naive negative control (deliberately weak):** the app verifies a
  server-supplied request artifact (the fixture's own `example.req` + `example.y`)
  against the pinned commitment, and on a pass releases *the channel stream* to
  the consumer. Shows why a verifier pass alone is insufficient; it says nothing
  about FlashProve being broken.
- **B, strong baseline (upstream-faithful):** the request file is built
  deterministically from the client's own prompt + observed transcript; the
  pinned commitment, the derived range, next-token and `--end-token none` are
  passed to `check_proof.py`; the full upstream pass contract is required
  (exit 0 + `result: outcome=verified|within-limits` + own commitment_id, range,
  claim=exact-match, next_token, request_tokens=64, record=1). On a pass the
  consumer receives a snapshot of the observed transcript; otherwise nothing.
- **B-sb, B under a shared-buffer serving architecture:** the consumer's reply
  object is a live view into the channel buffer the server may still write.
  Same check; different release-object mutability. Audited-architecture case.
- **C, candidate extension (justified by upstream-coverage.md):** on a pass the
  consumer receives a frozen transcript sliced out of the *checked request
  bytes* (positions r+1..e in-window + y when e==T), with a
  verdict cache keyed on (session, SHA-256 of checked request bytes) and
  explicit terminal states RELEASED / WITHHELD / INCONCLUSIVE. No signature is
  added; nothing makes an operator-generated transcript true; the release only
  ever contains bytes the real verifier checked. A nonce may bind sessions at
  the app layer; it is not part of the proof statement and proves no freshness.

## Completion / terminal semantics

The fixture has arbitrary tokens and **no natural-language EOS**: terminal
coverage is *fixture-declared* (`--end-token none`, 4-token reply including the
next token 199). A truncated or missing stream is **incomplete**, never
"verified-complete". Reordered *packets* are reassembled by sequence number in B, B-sb and C, so
their transcript is identical to the unshuffled one; naive A reads arrival order; reordered *semantic tokens* are a
different request and must reject. Full cryptographic proof replay of an
identical request is valid by design (upstream documents no freshness); the
session-level cache key in C is application policy, not a proof property. In C a
stream without a terminal complete marker is withheld without running a check.
