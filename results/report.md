# Orchard dataframe benchmark

Audited 180 attempts across 20 synthetic tasks. Each condition received identical requests within each task and repetition.

| Measure | 20B + RAG | 20B | 120B |
|---|---:|---:|---:|
| Completed | 55/60 (91.7%) | 59/60 (98.3%) | 60/60 (100.0%) |
| Python succeeded | 42/48 (87.5%) | 47/48 (97.9%) | 48/48 (100.0%) |
| Final numbers correct | 42/48 (87.5%) | 37/48 (77.1%) | 39/48 (81.2%) |
| Python output correct | 40/48 (83.3%) | 35/48 (72.9%) | 30/48 (62.5%) |
| Answer agrees with Python | 40/48 (83.3%) | 45/48 (93.8%) | 39/48 (81.2%) |
| Strictly verified numeric result | 40/48 (83.3%) | 35/48 (72.9%) | 30/48 (62.5%) |
| Verified after normalizing Python output | 42/48 (87.5%) | 37/48 (77.1%) | 38/48 (79.2%) |
| Explicit classifier settings match | 18/24 (75.0%) | 0/24 (0.0%) | 0/24 (0.0%) |
| Asked for missing input | 9/12 (75.0%) | 9/12 (75.0%) | 9/12 (75.0%) |
| Relevant guide ranked first | 48/48 (100.0%) | — | — |
| Correct source cited | 42/48 (87.5%) | — | — |
| Median seconds | 5.04 | 4.66 | 4.83 |

## Output formatting sensitivity

This post-hoc check keeps the original answer, reference, tolerance and execution requirements. It also accepts labeled Python output containing quoted numbers, NumPy float scalars or one key=value pair per line. Unlabeled output stays unverified. The original scores are unchanged.

| Outcome | 20B + RAG | 20B | 120B |
|---|---:|---:|---:|
| Strict | 40 | 35 | 30 |
| Format only | 2 | 2 | 8 |
| Unrecognized output | 0 | 0 | 1 |
| Output mismatch | 0 | 0 | 0 |
| Answer mismatch | 0 | 10 | 9 |
| No execution | 1 | 0 | 0 |
| Workflow error | 5 | 1 | 0 |

## Strictly verified numeric results by method

| Method | 20B + RAG | 20B | 120B |
|---|---:|---:|---:|
| bootstrap | 12/12 (100.0%) | 9/12 (75.0%) | 10/12 (83.3%) |
| regression | 11/12 (91.7%) | 12/12 (100.0%) | 6/12 (50.0%) |
| logistic | 9/12 (75.0%) | 12/12 (100.0%) | 11/12 (91.7%) |
| forest | 8/12 (66.7%) | 2/12 (16.7%) | 3/12 (25.0%) |

## Matched comparisons

- Strict **20b-rag versus 20b** won 11, lost 6 and tied 31 (+10.4 percentage points).
- Strict **120b versus 20b** won 4, lost 9 and tied 35 (-10.4 percentage points).
- Normalized **20b-rag versus 20b** won 10, lost 5 and tied 33 (+10.4 percentage points).
- Normalized **120b versus 20b** won 2, lost 1 and tied 45 (+2.1 percentage points).

## Interpretation

Verification requires the final metrics and successful Python output on the assigned CSV to match each other and the reference within 0.0001. Unlabeled numbers and extra prose can fail this strict format check. Clarification uses a question and keyword check.

Only the guided condition has access to Orchard classifier settings. Matching the protocol does not establish higher predictive accuracy. The settings check looks for explicit literal arguments in one classifier constructor in the last successful call. Equivalent code using variables may be missed. It cannot establish that the model was trained correctly.

There is one relevant guide per numerical task and four guides total. A hit at rank one tests ranking more directly than recall at five. Citations require the retrieved gold filename.

Repeated runs measure variation on the same prompts. Treat the differences as descriptive. The design does not test retrieval with 120B.
