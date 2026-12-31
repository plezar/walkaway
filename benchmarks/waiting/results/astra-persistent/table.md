# Astra comparison table

The table that #107 will place in the project README. `astra_report` calculates
the passage between the markers. See the [report](../astra-persistent.md).

<!-- astra-comparison -->

| Wait | Native: correct | Walkaway: correct | Native: median requests | Walkaway: median requests | Native: median delay, s | Walkaway: median delay, s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2 min | 3/3 | 3/3 | 5 (3) | 10 (3) | 4.46 (3) | 33.28 (3) |
| 5 min | 3/3 | 3/3 | 5 (3) | 10 (3) | 4.56 (3) | 8.21 (3) |
| 15 min | 3/3 | 3/3 | 5 (3) | 9 (3) | 3.93 (3) | 26.61 (3) |
| 30 min | 3/3 | 3/3 | 5 (3) | 9 (3) | 6.04 (3) | 26.34 (3) |
| 60 min | 3/3 | 3/3 | 5 (3) | 7 (3) | 5.21 (3) | 15.70 (3) |

Correct follow-ups are out of all attempts. Median model requests cover every attempt with complete usage, whatever its outcome. Median delay runs from publication of the result to the correct submission and covers correct attempts only. Parentheses give the number of attempts in each median. — means that there was none.

Model gpt-6.3-astra, effort persistent, codex-cli 0.180.0 with app server 0.180.0, walkaway 0.4.3. 3 pairs per duration of one small follow-up task, 30 of 30 scheduled attempts made. [Every attempt and how to check these numbers](../astra-persistent.md).

<!-- /astra-comparison -->
