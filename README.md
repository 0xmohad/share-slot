# ShareSlot

ShareSlot is an experimental standalone GenLayer Intelligent Contract for recording shared equipment offers and loan requests. It combines a semantic assessment of an offer and a request with deterministic quantity accounting and a small loan lifecycle. A community workshop, for example, can record ten folding chairs, assess a request for four, reserve them, and record their return.

The contract records what its users submit. It does not prove that equipment exists, that a handover occurred, or that two wallet addresses belong to different people.

## Workflow

1. An owner calls `create_offer` with an item description, loan terms, and a total quantity. The entire quantity begins as available.
2. A requester calls `request_loan` with the offer ID, their need, and a quantity. An owner may also create a request using the same address. The request begins as `PENDING`.
3. The owner or requester calls `assess`. The leader asks an LLM to compare the item and terms with the stated need. The model returns separate `item_fit` and `terms_fit` labels, each `MATCH`, `NO_MATCH`, or `UNCLEAR`, with quotes from the submitted texts.
4. Validators independently repeat the assessment. Each validator checks the leader's output structure and that the quotes are exact substrings of their respective inputs, then compares both labels with its own independently produced labels. Quotes can differ. After the nondeterministic block returns, the contract derives `NO_MATCH` if either label is `NO_MATCH`, otherwise `REVIEW` if either is `UNCLEAR`, otherwise `MATCH`.
5. Only the offer owner can `reserve` a `MATCH` request. The contract checks the current available quantity at reservation time and moves it to reserved. An assessment does not reserve stock on its own.
6. The owner calls `mark_handed`, moving the quantity from reserved to out. The requester calls `confirm_received` and `report_return`. Finally the owner calls `confirm_return`, moving the quantity from out back to available.

Before handover, the owner or requester can cancel a pending, assessed, or reserved request. Cancelling a reservation restores its quantity. An owner can close an offer to prevent new requests, assessments, and reservations; existing reservations can still be cancelled or completed. A closed offer cannot be reopened.

For each offer, deterministic transitions maintain `total = available + reserved + out`. A request may be recorded for more than the currently available quantity, up to the offer total. The final availability check happens at reservation, so competing requests cannot reserve more than the recorded available quantity through these methods.

## Consensus and limits

The semantic step is not a simple JSON-format vote. Each validator independently assesses both the item's fit and the terms' fit, and checks the leader's decision labels against its own. The contract rejects malformed output and quotations that do not appear in the corresponding submitted text. Different exact quotes are allowed when labels agree.

For `terms_fit`, `MATCH` means the model found no conflict in the supplied text. It is not a determination that every term has been explicitly accepted. A valid quote proves only that a substring is present, not that it is relevant or that the model's interpretation is correct. Model errors and prompt injection remain possible. Validator disagreement may prevent a result from being committed. `NO_MATCH` and `REVIEW` do not authorize a reservation; after a completed assessment, correction requires a new request.

## Interface

| Method | Purpose |
| --- | --- |
| `create_offer(item, terms, quantity)` | Register an offer; the caller becomes its owner. |
| `request_loan(offer_id, need, quantity)` | Create a request; the caller becomes its requester. |
| `assess(request_id)` | Owner or requester assesses a pending request. |
| `reserve(request_id)` | Owner reserves available quantity for a matching request. |
| `cancel(request_id)` | Owner or requester cancels before handover. |
| `mark_handed(request_id)` | Owner records handover of a reserved request. |
| `confirm_received(request_id)` | Requester records receipt. |
| `report_return(request_id)` | Requester reports the return. |
| `confirm_return(request_id)` | Owner records return and restores availability. |
| `close_offer(offer_id)` | Owner prevents new requests and reservations for an offer. |
| `get_offer(offer_id)` | Return the offer and quantity counters as JSON. |
| `get_request(request_id)` | Return the request, assessment, and status as JSON. |
| `get_counts()` | Return offer and request counts as JSON. |

Descriptions and terms must be 12 to 1,200 characters after trimming. Offer quantities are integers from 1 to 1,000. A requested quantity must be positive and cannot exceed the offer's total.

## Studio evidence

The version in this repository was deployed on GenLayer Studio at [`0xf0Bd13A940e7785a3924e079F0cD735ca26De35c`](https://explorer-studio.genlayer.com/address/0xf0Bd13A940e7785a3924e079F0cD735ca26De35c). Its [deployment](https://explorer-studio.genlayer.com/tx/0xf7012630738c3beda76792e7da13fd9681f7c0b5f860e60c1858480eb168a0c8) finalized with accepted consensus and successful constructor execution.

A single wallet submitted a synthetic example: ten indoor folding chairs and a request for four chairs for an indoor workshop. The [assessment](https://explorer-studio.genlayer.com/tx/0xa12f4a46c5f31f496b96b9a9afa17b13718090e981ee36440d5b394eff738ab8) finalized with accepted consensus and returned `MATCH` for both item and terms. The [reservation](https://explorer-studio.genlayer.com/tx/0x2e404d67115e4d7989a1b63613f27e0f7b4f42100cc1a433809e7ccd98225e3b) finalized successfully; a subsequent Studio read showed six available and four reserved.

The same wallet recorded [handover](https://explorer-studio.genlayer.com/tx/0xac1d5c1b2fd3645999487407b08608dd4a152b7c72f7ec27f3acdfd6673fabfc), [receipt](https://explorer-studio.genlayer.com/tx/0x67fb04e7146e6550aca7e334e8c5ee831c0757b354e331a9868b0f0ea11b7ab7), [return report](https://explorer-studio.genlayer.com/tx/0x86b42ad8c331aa54e157dc0ec48c80ef58f3b59e495d799739de6e73014d8d2c), and [return confirmation](https://explorer-studio.genlayer.com/tx/0xe98b140dee93a4a42b36e62ce62d542849202f39100d36212e0fe60083b4151f). All four transactions finalized with successful execution and accepted consensus. A subsequent Studio read showed ten available, zero reserved, and zero out. The readback was reported separately from the transaction receipts.

This is one self-attested example, not proof of a physical loan, two-party consent, general model accuracy, or security. The assessment uses GenLayer's nondeterministic consensus logic; the inventory transitions are deterministic contract code.

## Local tests

The following checks passed locally with Python 3.13.18, `genvm-linter` 0.11.0, `genlayer-test` 0.29.2, and a cached SDK v0.2.16 bundle:

```sh
python -m pip install genvm-linter==0.11.0 genlayer-test==0.29.2 pytest
python -m py_compile contracts/share_slot.py tests/test_direct.py
genvm-lint check contracts/share_slot.py
genvm-lint typecheck contracts/share_slot.py
python -m pytest -q tests/test_direct.py
```

The suite contains 41 Direct Mode cases covering the single-account lifecycle, separate-address access controls, stock invariants, competing reservations, cancellation, input validation, invalid model output, and validator disagreement. Model responses are mocked in these tests, so they do not establish live LLM behavior or network consensus. This environment used a cached SDK bundle after a download issue; a fresh environment may need a working download or a compatible cache.

## Safety and limitations

- Offers, requests, and results may be public and durable. Do not submit personal information, confidential details, or secrets. Model processing may use external services, depending on the network.
- A single wallet can be both owner and requester. When it is, all lifecycle acknowledgments are self-attested. Even different wallet addresses do not establish independent people or physical handover.
- Stock is a user-maintained on-chain count, not a verified inventory. No physical condition checks, deposits, payments, identity checks, due dates, automatic returns, or dispute resolution are implemented.
- After handover, progress requires the appropriate requester and owner calls. If a participant does not cooperate, the record and its quantity can remain stuck. Closing an offer does not resolve such a loan.
- Model output and validator agreement do not establish safety, legal compliance, actual stock, or a correct match. This contract is experimental, unaudited, and not production-ready.
