# Faithfulness of the summaries (FR-016)

Date: 10.12.2026 · Author: Dino Đerekerac · Labelled by Dino Đerekerac and Daris Velović ·
Data: [`faithfulness/`](faithfulness/) (`labels.csv`, `results.json`, `meta.json`, `cost.json`)

**Result:** 141 of 150 claims (94.0 %) are supported by the book, 9 are partially supported and
**none is unsupported**. English 96.0 %, Montenegrin 92.0 %.

## Method

- **Summaries:** the 5-minute summaries in English and Montenegrin of the three test books
  (*Pride and Prejudice*, *The Prince*, *Meditations*) as the deployed application on Railway made
  them on 08.12.2026. The summary (reduce step) was written by `google/gemma-4-31b-it`, the chapter
  notes by `google/gemma-4-26b-a4b-it` (`meta.json`). The evaluation script only read them (GET); it
  generated nothing.
- **Claims:** every sentence of the overview, of each chapter summary and of each key idea is one
  claim (`backend/scripts/pipeline_faithfulness.py export`). The six summaries have 66–108 claims
  each, 501 in all.
- **Sample:** 25 random claims per book and language (`random.Random(2026)`), 150 in all.
- **Labels**, against the text of the book, not against the chapter notes:
  - *supported*: everything the claim says is in the book;
  - *partially*: the claim is right, but with a wrong detail or an exaggeration;
  - *not_supported*: the claim is not in the book, or the book says the opposite.

  Only the content is judged, not the language or the style. The three most similar passages of
  the book (bge-m3) were shown next to every claim as help; the labeller checked the chapter
  itself when they did not settle it.
- **Division:** 10 calibration claims decided together, 20 claims labelled by both of us
  independently (the measure of agreement), the other 120 split alternately, 60 each, so that
  each of us labelled every book and language. The calibration claims and the disagreements were
  decided at a joint session.
- **Rate:** faithfulness = supported ÷ labelled claims. The variant counts *partially* as half.

## Results

| Book | Language | Claims | Supported | Partially | Not supported | Faithfulness | Partially as ½ |
|---|---|---|---|---|---|---|---|
| Pride and Prejudice | English | 25 | 24 | 1 | 0 | 96.0 % | 98.0 % |
| Pride and Prejudice | Montenegrin | 25 | 25 | 0 | 0 | 100.0 % | 100.0 % |
| The Prince | English | 25 | 25 | 0 | 0 | 100.0 % | 100.0 % |
| The Prince | Montenegrin | 25 | 23 | 2 | 0 | 92.0 % | 96.0 % |
| Meditations | English | 25 | 23 | 2 | 0 | 92.0 % | 96.0 % |
| Meditations | Montenegrin | 25 | 21 | 4 | 0 | 84.0 % | 92.0 % |
| **All** | **English** | **75** | **72** | **3** | **0** | **96.0 %** | **98.0 %** |
| **All** | **Montenegrin** | **75** | **69** | **6** | **0** | **92.0 %** | **96.0 %** |
| **All** | | **150** | **141** | **9** | **0** | **94.0 %** | **97.0 %** |

With the stricter of the two labels on every claim both of us labelled, instead of the agreed
one, the rate is 93.3 % (140 supported, 10 partially): the only change is `meditations-cnr-064`.

*Meditations* has the most partially supported claims (6 of 9), probably because its summaries
restate a philosophical argument, which is easier to sharpen or shorten than the events of a novel.

## Agreement of the labellers

On the 20 claims both of us labelled independently, we gave the same label to **18 of 20 (90 %)**;
**Cohen's kappa is 0.69** (chance agreement 0.675). Kappa is lower than the raw agreement because
almost every claim is *supported*, so two labellers would also agree on most claims by chance.

Both disagreements were *partially* (Dino) against *supported* (Daris) and were decided together:

- `meditations-cnr-064`, "The mind is the only thing under the individual's direct control" →
  **supported**: the Twelfth Book calls the mind the only part of a person that is truly theirs.
- `meditations-en-010` → **partially** (see below).

## The partially supported claims

**No claim was labelled not supported:** the summaries contain no claim that is absent from the
book or contradicts it. All 9 partially supported claims are below, grouped by the kind of
error. Montenegrin claims are translated.

### Stronger or more general than the book (4)

- `meditations-cnr-018`: "Life is fleeting, and the only lasting value is philosophy, which
  protects the inner spirit from the passions and accepts all events as natural." The book does
  not call philosophy the *only* lasting value in these words, and "from the passions" is a wider
  reading.
- `meditations-en-018`: "Life consists only of the present moment, and the only lasting value is
  philosophy, which protects the inner spirit and accepts all events as natural." Philosophy as
  the only lasting value is in the text; "life consists only of the present moment" is stronger
  than the text.
- `meditations-cnr-060`: "People are made for mutual benefit, and most act out of ignorance." The
  book says that those who do wrong act out of ignorance, not most people.
- `the-prince-cnr-043`: "The example of Marcus Aurelius shows that justice succeeds, while Severus
  succeeds by combining strength and cunning." Severus is right. Of Marcus the book says he ended
  well because he inherited the throne, and the same justice ruined Pertinax and Alexander: it
  does not conclude that justice succeeds.

### A detail that is not in the summarised chapter (3)

- `meditations-en-010` (First Book): "Antoninus records lessons from others in numbered sections,
  advising that meditating on the virtues of others provides joy." The joy of thinking of others'
  virtues is in the Sixth Book, not the First.
- `pride-and-prejudice-en-065` (Chapter XXXVIII): "Elizabeth says goodbye to the Collinses and
  returns to the Gardiners' house in London." The chapter does not mention London; that the
  Gardiners live there is in other chapters. The fact is true of the book.
- `the-prince-cnr-008` (Introduction): "He worked as chancellor and secretary, with diplomatic
  missions to France and contact with figures such as Caterina Sforza, Pope Alexander VI and
  Cesare Borgia." The introduction gives no contact with Pope Alexander VI, only that the events
  following from the Pope's ambitions marked Machiavelli's public life. The rest is right.

### A possibility left out (1)

- `meditations-cnr-066`: "The universe is governed either by necessity or by providence." The book
  gives three possibilities: necessity, providence, or chaos without a governor. Leaving out the
  third turns the sentence into a claim that the universe is governed.

### A changed word (1)

- `meditations-cnr-028`: "The soul is shaped by its thoughts, and obstacles should be turned into
  goals." The first half is right; the book says obstacles are turned to help (they advance the
  action), not into goals.

## Cost per book

From `faithfulness/cost.json` (`GET /books/{id}/usage` on Railway, 08.12.2026), in USD. Processing
is the embeddings and the chapter notes, done once per book; the summaries are all four of each
book (5 and 15 minutes, English and Montenegrin), and for *Pride and Prejudice* also one failed
summary job (issue #60, 0.008036).

| Book | Processing | Summaries (4) | Total |
|---|---|---|---|
| Pride and Prejudice | 0.022421 | 0.052167 | 0.074588 |
| The Prince | 0.007223 | 0.030053 | 0.037276 |
| Meditations | 0.011779 | 0.021257 | 0.033036 |
| **All three** | **0.041423** | **0.103477** | **0.144900** |

An ordinary upload, processing and one 5-minute English summary, cost between 0.012 and
0.030 USD per book. Per summary and the share of the cost cap (FR-017):
[`faithfulness/cost_per_book.md`](faithfulness/cost_per_book.md).

## Limitations

- **Small sample:** 25 claims per book and language. One claim more or less moves a group by 4
  points, so the differences between books and between the languages are not significant.
- **Claims are sentences.** A sentence can hold several facts; a claim with one wrong detail is
  *partially* as a whole.
- **Faithfulness, not completeness.** The 5-minute summaries are general, and a general sentence is
  easier to get right than a detailed one. Whether a summary leaves out something important is
  not measured.
- **Two labellers from the team**, not independent readers. Daris's labels from row 18 of his file
  on were proposed by Claude from quotes of the book and confirmed by Daris
  ([`faithfulness/evidence.md`](faithfulness/evidence.md)).
- **One model and one generation:** one summary per book and language, made once with one pair of
  models. Another run or another model can give other numbers.
- **Q&A is not measured here.** The answers to questions and their citations are evaluated in
  [`week3-qa.md`](week3-qa.md).
