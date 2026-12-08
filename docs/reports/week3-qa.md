# Week 3: Q&A evaluation on three books (Track A)

Date: 07.12.2026 · Author: Dino Đerekerac · Requirements: FR-010, FR-011 · Contract: pipeline 1.1,
sections 11–14

## What was run

- **Questions:** `backend/tests/fixtures/qa/questions.json`, 10 per book for *Pride and Prejudice*
  (EPUB, 63 chapters), *The Prince* (PDF, 31) and *Meditations* (EPUB, 17). Per book: 6 English
  questions the book answers, 1 Montenegrin question it answers, 1 Montenegrin and 2 English
  questions it does not answer (a general one such as "What is the capital of Australia?" and one
  close to the book's topic). The expected chapter of every answerable question was checked in the
  parsed text of the book; positions are those of `tests/fixtures/books/expected/*.json`.
- **Pipeline:** `backend/scripts/pipeline_qa_try.py` (no database): real parser and chunker →
  `embed_texts()` for every chunk in batches of 32 → for every question `embed_texts()` (step qa),
  cosine distance in memory, top 8 → `answer_question()` with `context_tokens=8192` →
  `validate_answer()`. `MAX_RELEVANT_DISTANCE` was off (`None`), so every question reached the model.
- **Models and provider:** Ollama 0.40.19 on the developer's machine, `bge-m3` for embeddings and
  `gemma3:12b` for answers (`LLM_MODEL_STRONG`), `OLLAMA_CONTEXT_LENGTH=8192`.
- **Hardware:** AMD Ryzen 7 5800X, 16 GB RAM, AMD Radeon RX 6600 (8 GB), Windows 11. gemma3:12b
  does not fit the GPU: Ollama ran it 67 % on the GPU and 33 % on the CPU, which explains the times
  below. A hosted provider (OpenRouter) would be much faster; times here are not the targets of 4.1.
- **Grading:** every answer to a question the book answers was read by hand against the book:
  *correct* (answers the question, nothing wrong), *partial* (right core, but something wrong, missing
  or garbled) or *wrong* (no answer or a wrong one). Every kept statement was compared with its quote.

The JSON reports of the runs are not in the repository (they are written outside it).

## Results per book

| | Pride and Prejudice | The Prince | Meditations | All |
|---|---|---|---|---|
| Chunks / embedding of the book | 343 / 52.4 s | 136 / 21.9 s | 202 / 39.1 s | 681 |
| recall@8 (answerable questions whose chapter is in the top 8) | 4/7 | 7/7 | 7/7 | **18/21 (86 %)** |
| Mean rank of the expected chapter (when found) | 2.75 | 1.00 | 2.43 | 1.94 |
| Answers: correct / partial / wrong | 2 / 2 / 3 | 4 / 1 / 2 | 4 / 3 / 0 | **10 / 6 / 5** |
| Citations given by the model → verified by the check | 10 → 8 (80 %) | 16 → 12 (75 %) | 13 → 11 (85 %) | **39 → 31 (79 %)** |
| Statements given → kept | 10 → 8 | 16 → 12 | 13 → 11 | 39 → 31 |
| Citations in the final answers (shared quotes merged) | 7 | 12 | 10 | 29 |
| Unanswerable questions refused (`answerable=false`) | 3/3 | 3/3 | 3/3 | **9/9** |
| Answerable questions refused | 3 | 2 | 0 | 5 |
| Time per question, mean (answerable / unanswerable) | 54.9 / 38.3 s | 74.6 / 36.1 s | 57.1 / 38.6 s | 62.2 / 37.7 s |
| Input tokens per question, mean | 4,277 | 4,116 | 4,377 | 4,257 |
| Output tokens per question, mean (answerable / unanswerable) | 103 / 12 | 172 / 12 | 122 / 12 | 132 / 12 |

Every question took one LLM call (no second try was needed). No passage was dropped to fit the
context: the 8 passages took about 4,300 input tokens, well under the 6,742 available. The first
question (tp-01, 140.7 s) includes loading the model. The input tokens include the embedding of the
question (about 10–20 tokens).

### Grades of the 21 answerable questions

| Id | Rank | Grade | Note |
|---|---|---|---|
| pp-01 Darcy about Elizabeth at the ball | – | partial | Chapter III ("tolerable; but not handsome enough") not retrieved; the answer uses chapter VI ("looked at her without admiration at the ball") and his later admiration |
| pp-02 Why Elizabeth refuses Collins | 3 | partial | "You could not make me happy" is right; statement 3 is invented (see below) |
| pp-03 Whom Charlotte marries | 3 | wrong | Both quotes rejected for one wrong word: "**she** proceeded to inform them…" (book: "he"), "**she** accepted him solely…" (book: "who") |
| pp-04 Elizabeth's answer to Darcy's first proposal | – | wrong | Chapter XXXIV not retrieved; the model refused |
| pp-05 With whom Lydia runs away | 4 | correct | Wickham; the quote (Lydia's letter) supports it only indirectly |
| pp-06 Lady Catherine's demand | – | wrong | Chapter LVI not retrieved; the model refused |
| pp-07 Bingley's income (cnr) | 1 | correct | "četiri do pet tisuća funti" |
| tp-01 Loved or feared | 1 | partial | "much safer to be feared than loved" is right; statement 3 is not supported by its quote |
| tp-02 Mercenaries | 1 | correct | |
| tp-03 Flatterers | 1 | wrong | Both quotes reworded ("he ought to choose the wise men", book: "by choosing the wise men"; "he ought to listen to no one", book: "he should"), so all statements were removed |
| tp-04 Fox and lion | 1 | wrong | Quotes stitched from sentences that are not adjacent; removed |
| tp-05 Fortune | 1 | correct | |
| tp-06 Why Ramiro was killed | 1 | correct | One of two statements removed; the kept one gives the reason |
| tp-07 The best fortress (cnr) | 1 | correct | |
| md-01 Grandfather Verus | 1 | partial | Statement 2 attributes to the grandfather what the book says of "him that begot me" (the father) |
| md-02 Where to retire | 1 | correct | |
| md-03 Unwilling to rise | 1 | correct | Two of three statements removed (quotes with words left out) |
| md-04 Best revenge | 5 | partial | Right, but the same sentence three times |
| md-05 Bitter cucumber | 1 | correct | |
| md-06 The emerald | 1 | partial | Right, but "Passage XII" is written into the answer (the model numbered the passage by the book's section) |
| md-07 Alexander and his mule driver (cnr) | 7 | correct | |

All 5 wrong answers are refusals (`answerable=false`): the system never gave a wrong fact as an
answer to a question the book answers. 2 came from retrieval (pp-04, pp-06), 3 from quotes the check
rejected (pp-03, tp-03, tp-04).

## Montenegrin

| Id | Retrieval (question cnr, book en) | Nearest distance | Answer |
|---|---|---|---|
| pp-07 | rank 1 | 0.529 | correct |
| tp-07 | rank 1 | 0.421 | correct |
| md-07 | rank 7 | 0.540 | correct |
| pp-08, tp-08, md-08 (not in the book) | – | 0.577, 0.567, 0.555 | refused, message in Montenegrin |

- **Retrieval between languages works:** all three chapters were in the top 8, but the distances are
  about 0.1 larger than for English questions (mean 0.390 for the 18 answerable English questions,
  0.497 for the three Montenegrin ones), and md-07 found its chapter only at rank 7.
- **Script:** Latin only in all answers; no Cyrillic (the retry for Cyrillic was never needed).
- **Ijekavica:** no ekavian form appeared, but the answers are short and contain few words with a
  jat reflex, so this is a weak test.
- **Cases and wording:** mostly correct ("ne bude omržen od naroda", "završili su na isti način
  nakon smrti"). Problems: "nećete manjkati stranaca" (a calque, should be "neće nedostajati
  stranaca"), "tisuća" (Croatian; Montenegrin "hiljada"), "Prema informacijama iz izvora" (stiff).
  The quotes stay in English, as the book is in English.

## Examples

**Good (tp-02, Why are mercenaries dangerous to a prince?):**
> Mercenaries are useless and dangerous, and a prince who relies on them will not be secure [1].
> Mercenaries are disunited, ambitious, and without discipline… [2]

[1] "Mercenaries and auxiliaries are useless and dangerous; and if one holds his state based on
these arms, he will stand neither firm nor safe;" · [2] "for they are disunited, ambitious, and
without discipline, unfaithful, valiant before friends, cowardly before enemies;"

**Good (tp-07, Montenegrin, Koja je najbolja tvrđava za vladara?):**
> Najbolja moguća tvrđava je - da vladar ne bude omržen od naroda, jer iako drži tvrđave, one ga
> neće spasiti ako ga narod mrzi… [1]

[1] "the best possible fortress is—not to be hated by the people, because, although you may hold
the fortresses, yet they will not save you if the people hate you"

**Bad (pp-02, Why does Elizabeth refuse Mr. Collins's proposal?):**
> …She also said she could not make him happy and that she was the last woman in the world who
> would make him so [1]. Elizabeth felt that she would be disrespectful to Mr. Collins's feelings if
> she accepted his proposal [2].

[2] "I thank you again and again for the honour you have done me in your proposals, but to accept
them is absolutely impossible." The quote is real and was verified, but it says nothing about
disrespect: the statement is invented and passed the check.

## Statements with a real quote that does not support them

The check only proves that the quote is in the passage, not that it supports the statement. Of the
31 kept statements, 4 are not supported by their quote and 2 only in part:

| Id | Statement | Quote |
|---|---|---|
| tp-01 | "Men are ungrateful, fickle, false, cowardly, covetous" | "men loving according to their own will and fearing according to that of the prince" |
| md-01 | "He also learned shamefastness and manlike behavior from the memory of his grandfather" | "From the fame and memory of him that begot me…" (the father) |
| pp-02 | "…she is not one of those young ladies who risk their happiness on the chance of being asked a second time" | "I am perfectly serious in my refusal. You could not make me happy…" (the claim is in the chunk, but not in this quote) |
| pp-02 | "Elizabeth felt that she would be disrespectful to Mr. Collins's feelings if she accepted" | "I thank you again and again for the honour…" |
| tp-02 (partly) | "In war, mercenaries will abandon the prince, and in peace, they rob him" | "for in peace one is robbed by them, and in war by the enemy" |
| pp-05 (partly) | "Lydia runs away from Brighton with Mr. Wickham" | "I am going to Gretna Green, and if you cannot guess with who…" |

This is the known limit of FR-011 as specified: checking support would need a second model call
(an entailment check per statement) or a stricter prompt; both are left open.

## Threshold (`MAX_RELEVANT_DISTANCE`)

Distance of the nearest passage:

| Group | n | Range | Values |
|---|---|---|---|
| The book answers | 21 | 0.281 – 0.540 | 0.281, 0.287, 0.304, 0.307, 0.337, 0.352, 0.358, 0.381, 0.398, 0.402, 0.410, 0.421, 0.423, 0.433, 0.440, 0.442, 0.447, 0.484, **0.529** (cnr), **0.536**, **0.540** (cnr) |
| The book does not answer | 9 | 0.433 – 0.639 | **0.433** (pp-10, children of Elizabeth and Darcy), **0.481** (md-10, gladiator fights), **0.524** (tp-10, Austerlitz), 0.555, 0.567, 0.577, 0.612, 0.615, 0.639 |

The smallest value that lets all 21 answerable questions through is 0.540. It would refuse 6 of the
9 unanswerable questions, but the three questions close to the book's topic (0.433, 0.481, 0.524)
lie inside the range of the answerable ones. The groups overlap, so **the threshold stays `None`**,
as the task requires. Other reasons: the three largest answerable distances are two Montenegrin
questions and one English (0.529, 0.536, 0.540), so a value at 0.54 would leave no margin for
Montenegrin questions; and the model itself refused all 9 unanswerable questions, at about 38 s and
12 output tokens each. A threshold would only save those calls. The reason and the numbers are in
the comment of `MAX_RELEVANT_DISTANCE` in `qa.py`.

## Open problems

1. **Quotes that are almost verbatim are rejected** (3 of 5 wrong answers, and 8 of 39 citations;
   addressed, see "After the quote fix").
   gemma3:12b changes a pronoun at the start ("she proceeded" for "he proceeded"), leaves out words in
   the middle, or joins sentences that are not adjacent. Proposals: (a) in the prompt, ask for one
   sentence of at most about 25 words, copied character by character; (b) when a quote is not found,
   accept the longest part of it that is in the passage (at least, say, 8 words) and store that part.
   (b) changes the behaviour of `answer_question()`, so it needs its own pull request and tests.
2. **Retrieval of dialogue in Pride and Prejudice** (recall 4/7): questions about a scene ("How does
   Elizabeth answer Darcy's first proposal?") do not find chapters that consist of dialogue. Options:
   more passages (k = 12) where the context allows, or embedding the chapter title or notes with the
   chunk.
3. **Unsupported statements pass the check** (6 of 31, section above).
4. **Form of the answers:** repeated statements (md-04) and "Passage XII" in the text (md-06).
   Duplicate statements could be removed in `_assemble()`; the prompt could forbid passage
   references in the text.
5. **Montenegrin wording:** Croatian words ("tisuća") and calques; the language instruction could
   list a few words to prefer ("hiljada", not "tisuća").
6. **Not measured:** the hosted provider (OpenRouter) and models other than gemma3:12b; the set is
   small (21 + 9 questions), so the percentages are rough.

## After the quote fix

07.12.2026, same models, machine and script (`--id tp-03 --id tp-04 --id md-03 --id pp-03`). Two
changes (open problem 1): the prompt asks for one unbroken quote from one sentence, at most 15
words, copied letter by letter; and a quote that is not in the passages as it is is shortened to
its longest unbroken run of whole words that is (at least 6 words and half of the quote; the stored
quote is still the chunk's own text, warning "quote shortened to its verbatim part").

| Id | Before: statements kept, grade | After: statements kept, grade | What helped |
|---|---|---|---|
| tp-03 Flatterers | 0/2, wrong (refused) | 3/3, correct | exact quotes this time |
| tp-04 Fox and lion | 0/1, wrong (refused) | 1/1, correct | exact quote this time |
| md-03 Unwilling to rise | 1/3, correct | 3/3, correct | 1 quote shortened (16 of 31 words) |
| pp-03 Whom Charlotte marries | 0/2, wrong (refused) | 2/2, correct | 1 quote shortened (22 of 23 words: "she proceeded" → "proceeded") |
| **All four** | 1/8 statements, 1 correct | **9/9 statements, 4 correct** | |

Overall that would move the 21 answerable questions from 10 / 6 / 5 (correct / partial / wrong) to
13 / 6 / 2. This assumes the other answers stay the same, which was not measured.

Limits of this check:
- One run per question. gemma3:12b samples its answer, so the exact quotes in tp-03 and tp-04 may
  come from the new prompt or from chance.
- The 15-word limit is mostly ignored: 7 of the 9 quotes had more than 15 words (16 to 34). All of
  them were either verbatim or correctly shortened.
- In md-03 the model wrote "stirred up...Am I" without spaces, so the kept part ended at "stirred".
  Under the stricter rule below that quote is not accepted at all (15 of its 31 words are left
  out).
- The shortened quote can be less specific than the statement, for example md-03 statement 1
  ("…unwilling to do what you were born to do") keeps only "it is to go about a man's work that I
  am stirred". The known limit (a real quote that does not fully support the statement) still
  applies.

## After the stricter rule (review of #57)

08.12.2026, same models, machine and script. The review of #57 showed that the rule above can
store an altered quote as verified: a part of half the quote can leave out the words that carry
the claim ("It is [not] true that …", or a stock phrase "it is necessary for a prince to" with a
different ending). The rule is now (pipeline contract 1.2, section 12 rule 4): at most 2 words of
the quote may be left out, none of them may be in the passage within 3 words of the part (else the
model left out or changed a word inside the quote), and words are compared whole, so a part never
ends inside "can't" or "well-known".

The 9 questions the books do not answer (pp-08..10, tp-08..10, md-08..10, three of them in
Montenegrin) were asked again: **9 of 9 refused** with the "does not appear to answer" message, no
statement kept and no quote shortened. The four questions above:

| Id | Statements kept, grade | Shortened quotes |
|---|---|---|
| tp-03 Flatterers | 3/3, correct | none, all exact |
| tp-04 Fox and lion | 2/2, correct | none, both exact; quote [1] ("a wise lord cannot … keep faith") does not support its statement, the known limit above |
| md-03 Unwilling to rise | 1/3, correct | none; two quotes are rejected: one is not in the book in that form, the other has a typo inside ("every tree md plant...are intent") |
| pp-03 Whom Charlotte marries | 2/2, correct | 1 (22 of 23 words: "she proceeded" → "proceeded"), still accepted |

All four stay correct, so the estimate above (13 / 6 / 2) does not change; it is still an
assumption for the other 17 answerable questions, and still one sampled run per question. md-03
keeps fewer statements than under the first rule (1 instead of 3): the price of not accepting
quotes with words left out inside them.
