# Astra comparison table so far

The table that #107 will place in the project README. `astra_report` calculates
the passage between the markers. See the [report](../astra-persistent.md).

<!-- astra-comparison -->

| Wait | Native: correct | Walkaway: correct | Native: median requests | Walkaway: median requests | Native: median delay, s | Walkaway: median delay, s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2 min | 3/3 | 3/3 | 5 (3) | 10 (3) | 4.46 (3) | 33.28 (3) |
| 5 min | 3/3 | 3/3 | 5 (3) | 10 (3) | 4.56 (3) | 8.21 (3) |
| 15 min | 0/0 | 0/0 | — (0) | — (0) | — (0) | — (0) |
| 30 min | 0/0 | 0/0 | — (0) | — (0) | — (0) | — (0) |
| 60 min | 0/0 | 0/0 | — (0) | — (0) | — (0) | — (0) |

Correct follow-ups are out of all attempts. Median model requests cover every attempt with complete usage, whatever its outcome. Median delay runs from publication of the result to the correct submission and covers correct attempts only. Parentheses give the number of attempts in each median. — means that there was none.

Model gpt-6.3-astra, effort persistent, codex-cli 0.180.0 with app server 0.180.0, walkaway 0.4.3. 3 pairs per duration of one small follow-up task, 12 of 30 scheduled attempts made and 18 not made. [Every attempt and how to check these numbers](../astra-persistent.md).

<!-- /astra-comparison -->
