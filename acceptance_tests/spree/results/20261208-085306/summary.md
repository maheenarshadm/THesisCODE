# Spree acceptance test run

Results directory: `D:\maheen\THesisCODE\.claude\worktrees\dreamy-ramanujan-d12b98\acceptance_tests\spree\results\20261208-085306`

| Verdict | Tests |
|---|---|
| BLOCKED | 3 |
| ERROR | 3 |
| FAIL | 1 |
| PARTIAL | 6 |
| PASS | 58 |

## Per suite

| Suite | PASS | PARTIAL | FAIL | BLOCKED | ERROR |
|---|---|---|---|---|---|
| TVV | 12 | 0 | 0 | 0 | 0 |
| ITE | 13 | 0 | 0 | 0 | 0 |
| TAV | 3 | 4 | 0 | 1 | 0 |
| TPD | 7 | 0 | 0 | 0 | 0 |
| ULE | 3 | 2 | 0 | 2 | 0 |
| CGE | 7 | 0 | 0 | 0 | 0 |
| FOE | 4 | 0 | 1 | 0 | 1 |
| OUP | 2 | 0 | 0 | 0 | 2 |
| VTS | 7 | 0 | 0 | 0 | 0 |

## Per DMN rule

| Rule | Tests |
|---|---|
| CGE.R1 | CGE-01 PASS, CGE-07 PASS |
| CGE.R2 | CGE-02 PASS |
| CGE.R3 | CGE-03 PASS, CGE-04 PASS |
| CGE.R4 | CGE-05 PASS, CGE-06 PASS |
| FOE.R1 | FOE-01 PASS, FOE-01 PASS |
| FOE.R2 | FOE-02 PASS, FOE-03 PASS |
| FOE.R3 | FOE-04 ERROR, FOE-05 PASS, FOE-06 FAIL |
| ITE.R1 | ITE-01 PASS, ITE-02 PASS, ITE-05 PASS |
| ITE.R2 | ITE-03 PASS, ITE-04 PASS |
| ITE.R3 | ITE-06 PASS, ITE-07 PASS, ITE-09 PASS, ITE-12 PASS |
| ITE.R4 | ITE-08 PASS, ITE-10 PASS, ITE-11 PASS, ITE-13 PASS |
| OUP.R1 | OUP-01 PASS, OUP-01 PASS, OUP-04 PASS |
| OUP.R2 | OUP-02 ERROR, OUP-02 ERROR |
| OUP.R3 | OUP-03 ERROR, OUP-03 ERROR |
| TAV.R1 | TAV-01 PARTIAL, TAV-05 PARTIAL, TAV-08 BLOCKED |
| TAV.R2 | TAV-02 PARTIAL, TAV-07 PARTIAL |
| TAV.R3 | TAV-03 PASS, TAV-04 PASS, TAV-06 PASS |
| TPD.R1 | TPD-01 PASS, TPD-01 PASS, TPD-02 PASS, TPD-02 PASS |
| TPD.R2 | TPD-03 PASS, TPD-04 PASS, TPD-05 PASS |
| TPD.R3 | TPD-06 PASS, TPD-07 PASS |
| TVV.R1 | TVV-01 PASS, TVV-10 PASS, TVV-11 PASS, TVV-12 PASS |
| TVV.R2 | TVV-03 PASS, TVV-11 PASS |
| TVV.R3 | TVV-05 PASS, TVV-12 PASS |
| TVV.R4 | TVV-07 PASS, TVV-10 PASS |
| TVV.R5 | TVV-08 PASS |
| ULE.R1 | ULE-01 PASS |
| ULE.R2 | ULE-02 BLOCKED, ULE-03 BLOCKED |
| ULE.R3 | ULE-04 PARTIAL, ULE-06 PARTIAL |
| ULE.R4 | ULE-05 PASS, ULE-07 PASS |
| VTS.R1 | VTS-01 PASS, VTS-01 PASS, VTS-02 PASS, VTS-02 PASS, VTS-07 PASS |
| VTS.R2 | VTS-03 PASS, VTS-04 PASS |
| VTS.R3 | VTS-05 PASS, VTS-06 PASS |

## Not passing

- **TAV-01** PARTIAL: 422 processing_error: The coupon code is expired (refused, but the answer does not say NOT_YET_STARTED)
- **TAV-02** PARTIAL: 422 processing_error: The coupon code is expired
- **TAV-05** PARTIAL: 422 processing_error: The coupon code is expired (refused, but the answer does not say NOT_YET_STARTED)
- **TAV-07** PARTIAL: 422 processing_error: The coupon code is expired
- **TAV-08** BLOCKED: promotion refused: 422 validation_error: Expires At must be later than start date
- **ULE-02** BLOCKED: promotion with usage_limit 0 refused: 422 validation_error: Usage Limit must be greater than 0
- **ULE-03** BLOCKED: promotion with usage_limit -1 refused: 422 validation_error: Usage Limit must be greater than 0
- **ULE-04** PARTIAL: 422 processing_error: Coupon code usage limit exceeded
- **ULE-06** PARTIAL: 422 processing_error: Coupon code usage limit exceeded
- **FOE-04** ERROR: POST /api/v3/store/carts/cart_LYpHOn63Vw/complete -> 422: {"error": {"code": "cart_cannot_complete", "message": "{code: \"validation_failed\", errors: [{code: \"email_required\", step: \"address\", field: \"email\", message: \"Email address is required\"}]}"}}
- **FOE-06** FAIL: 201 applied, discount 5.00 (expected no discount)
- **OUP-02** ERROR: POST /api/v3/store/carts/cart_6AgxZbenF4/complete -> 422: {"error": {"code": "cart_cannot_complete", "message": "{code: \"validation_failed\", errors: [{code: \"email_required\", step: \"address\", field: \"email\", message: \"Email address is required\"}]}"}}
- **OUP-03** ERROR: precondition from OUP-02 (completed order with the coupon) missing
