# Native Codex and Walkaway on gpt-6.2-sol at effort low

<!-- astra-comparison -->

| Wait | Native: correct | Walkaway: correct | Native: median requests | Walkaway: median requests | Native: median delay, s | Walkaway: median delay, s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2 min | 3/3 | 3/3 | 10 (3) | 6 (3) | 3.37 (3) | 8.16 (3) |
| 5 min | 3/3 | 3/3 | 11 (3) | 6 (3) | 3.30 (3) | 6.58 (3) |
| 15 min | 3/3 | 3/3 | 22 (3) | 7 (3) | 3.16 (3) | 8.23 (3) |
| 30 min | 3/3 | 3/3 | 38 (3) | 7 (3) | 3.48 (3) | 9.88 (3) |
| 60 min | 2/3 | 3/3 | 66 (3) | 7 (3) | 4.39 (2) | 10.38 (3) |

Correct follow-ups are out of all attempts. Median model requests cover every attempt with complete usage, whatever its outcome. Median delay runs from publication of the result to the correct submission and covers correct attempts only. Parentheses give the number of attempts in each median. — means that there was none.

Model gpt-6.2-sol, effort low, codex-cli 0.180.0 with app server 0.180.0, walkaway 0.4.3. 3 pairs per duration of one small follow-up task, 30 of 30 scheduled attempts made. [Every attempt and how to check these numbers](../gpt-6.2-sol-low.md).

<!-- /astra-comparison -->
