# Cost per book (FR-016)

What the three evaluation books cost on the deployed application, for the evaluation report.
Read from the `llm_usage` table of the production database on 08.12.2026 (read-only queries,
sums only), joined with `jobs`, so the cost of the summaries is split by length and language.
`cost.json` in this folder has the same totals per step from `GET /books/{id}/usage`; the totals
of the two agree for all three books.

The books are the demo library, processed on 08.12.2026 with these models and prices
(`backend/config/prices.json`, USD per million tokens):

| Step | Model | Input | Output |
|---|---|---|---|
| Embeddings (`embed`) | `baai/bge-m3` | 0.01 | 0 |
| Chapter notes (`map`) | `google/gemma-4-26b-a4b-it` | 0.0765 | 0.255 |
| Book summary (`reduce`) | `google/gemma-4-31b-it` | 0.20 | 0.40 |
| Answer to a question (`qa`) | `google/gemma-4-31b-it` | 0.20 | 0.40 |

The cost is computed by the application from the tokens the provider reports and these prices.
It was not compared with OpenRouter's invoice.

## Processing a book (once per book)

| Book | Words | Chapters | Chunks | Embeddings | Chapter notes | Processing | Per 1,000 words |
|---|---|---|---|---|---|---|---|
| The Prince (PDF) | 47,574 | 31 | 136 | 0.000648 | 0.006575 | **0.007223** | 0.000152 |
| Meditations (EPUB) | 71,819 | 17 | 202 | 0.001016 | 0.010763 | **0.011779** | 0.000164 |
| Pride and Prejudice (EPUB) | 125,920 | 63 | 343 | 0.001744 | 0.020677 | **0.022421** | 0.000178 |

All amounts in USD. Each book was processed at the first try.

## Summaries (once per book, length and language)

| Book | 5 min, English | 5 min, Montenegrin | 15 min, English | 15 min, Montenegrin | All four |
|---|---|---|---|---|---|
| The Prince | 0.005136 | 0.007570 | 0.006533 | 0.010814 | 0.030053 |
| Meditations | 0.002295 | 0.003513 | 0.006438 | 0.009011 | 0.021257 |
| Pride and Prejudice | 0.007423 | 0.009672 | 0.012374 | 0.014662 | 0.044131 |

The Montenegrin summary cost more than the English one of the same length in all six pairs
(between 1.2 and 1.7 times).

One summary job failed and was paid for: the first 5-minute Montenegrin summary of *Pride and
Prejudice* ended with `SUMMARY_INVALID` after 8 calls (0.008036 USD), and the second job made the
summary (the 0.009672 in the table). This is the failure of issue #60.

## Cost per book

| Book | Processing and one 5-minute summary in English | Everything: processing, four summaries, failed tries | Share of the limit of 0.35 USD (FR-017) |
|---|---|---|---|
| The Prince | 0.012359 | 0.037276 | 10.7% |
| Meditations | 0.014074 | 0.033036 | 9.4% |
| Pride and Prejudice | 0.029844 | 0.074588 | 21.3% |

The first column is what an ordinary upload costs: a book and one summary. The whole demo library,
with all twelve summaries, cost 0.144900 USD.

## Questions

Nobody had asked a question about a demo book when this was read. On the other books in the
database, 8 questions (6 answered, 2 refused) cost 0.007518 USD together, about 0.0009 USD per
question. A question is two calls: the embedding of the question and the answer.

## Limits of these numbers

- One run per book, on one day, with one pair of models. A retry inside a job (an invalid answer
  asked again) is part of the job's cost and is not shown separately.
- `llm_usage` rows are deleted with their book, so the table holds only the books that still
  exist. On 08.12.2026 it had 475 calls for 0.206245 USD since 01.12.2026; books deleted before
  that day (for example the ones of the live check, if they were deleted) are not in that sum, so
  it is not the amount spent at the provider.
- The seven other books in the database with status `failed` have a recorded cost of 0.
