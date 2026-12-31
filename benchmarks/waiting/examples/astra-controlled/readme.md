# Controlled README example

This stands in for the README of the repository. `astra_report` replaces the
passage between the markers.

<!-- astra-comparison -->

**Controlled example.** These numbers are made up. No trial was run.

| Wait | Native: correct | Walkaway: correct | Native: median requests | Walkaway: median requests | Native: median delay, s | Walkaway: median delay, s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2 min | 3/3 | 3/3 | 9 (3) | 7 (3) | 3.50 (3) | 11.50 (3) |
| 5 min | 3/3 | 3/3 | 16.5 (2) | 8 (3) | 3.00 (3) | 8.00 (3) |
| 15 min | 2/3 | 2/3 | 28 (3) | 8 (3) | 3.50 (2) | 10.00 (2) |
| 30 min | 0/3 | 3/3 | 6 (3) | 7 (3) | — (0) | 8.50 (3) |
| 60 min | 2/3 | 2/2 | 119.5 (2) | 7.5 (2) | 6.00 (2) | 11.50 (2) |

Correct follow-ups are out of all attempts. Median model requests cover every attempt with complete usage, whatever its outcome. Median delay runs from publication of the result to the correct submission and covers correct attempts only. Parentheses give the number of attempts in each median. — means that there was none.

Model gpt-6.3-astra, effort persistent, codex-cli 0.180.0 with app server 0.180.0, walkaway 0.4.3. 3 pairs per duration of one small follow-up task, 29 of 30 scheduled attempts made and 1 not made. [Every attempt and how to check these numbers](report.md).

<!-- /astra-comparison -->
