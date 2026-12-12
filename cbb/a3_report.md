# A3 candidate: recency-weighted ratings

Walk-forward; half-life chosen on 2022-25 only; 2026 shown as a development check. "vs close" = how far the model sits from the closing line (lower = closer to the market).

| market | half-life (days) | tune MAE vs result | tune MAE vs close | 2026 MAE vs result | 2026 MAE vs close |
|---|---|---|---|---|---|
| sides | none (A0) | 9.050 | 2.195 | 9.236 | 2.144 |
| sides | 120 | 9.090 | 2.348 | 9.268 | 2.297 |
| sides | 60 | 9.169 | 2.626 | 9.346 | 2.621 |
| sides | 40 | 9.271 | 2.944 | 9.465 | 3.038 |
| sides | 25 | 9.449 | 3.449 | 9.697 | 3.715 |
| totals | none (A0) | 13.075 | 2.255 | 13.729 | 2.842 |
| totals | 120 | 13.060 | 2.251 | 13.710 | 2.804 |
| totals | 60 | 13.065 | 2.362 | 13.717 | 2.892 |
| totals | 40 | 13.086 | 2.549 | 13.747 | 3.059 |
| totals | 25 | 13.153 | 2.973 | 13.838 | 3.452 |

Chosen half-life for sides (by tune MAE vs result): **none**

Chosen half-life for totals (by tune MAE vs result): **120**
