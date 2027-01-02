# Native Codex and Walkaway on gpt-6-luna at effort low

<!-- astra-comparison -->

| Wait | Native: correct | Walkaway: correct | Native: median requests | Walkaway: median requests | Native: median delay, s | Walkaway: median delay, s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2 min | 3/3 | 3/3 | 10 (3) | 7 (3) | 4.18 (3) | 9.13 (3) |
| 5 min | 3/3 | 3/3 | 13 (3) | 7 (3) | 3.89 (3) | 7.00 (3) |
| 15 min | 3/3 | 2/3 | 34 (3) | 7 (3) | 3.21 (3) | 8.46 (2) |
| 30 min | 0/3 | 3/3 | 30 (3) | 8 (3) | — (0) | 10.65 (3) |
| 60 min | 2/3 | 3/3 | 121 (3) | 7 (3) | 3.90 (2) | 9.18 (3) |

Correct follow-ups are out of all attempts. Median model requests cover every attempt with complete usage, whatever its outcome. Median delay runs from publication of the result to the correct submission and covers correct attempts only. Parentheses give the number of attempts in each median. — means that there was none.

Model gpt-6-luna, effort low, codex-cli 0.180.0 with app server 0.180.0, walkaway 0.4.3. 3 pairs per duration of one small follow-up task, 30 of 30 scheduled attempts made. [Every attempt and how to check these numbers](../gpt-6-luna-low.md).

<!-- /astra-comparison -->
