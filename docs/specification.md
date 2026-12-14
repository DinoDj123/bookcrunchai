# bookcrunch.ai — Software Specification v1.6 (Markdown copy)

Team Bookcrunch.ai · Daris Velović, Dino Đerekerac · Mentors: Ana Pješivac, Tamara Pavlović · 27.11.2026

> This is a text copy of `bookcrunch_software_specification_v1.6.docx` so that Claude Code can read it.
> The Word document is the official version sent to the mentors; diagrams and wireframes are only there.
> When the Word document changes, regenerate this file.

# 1. Introduction

## 1.1 Project Overview

bookcrunch.ai is a web application that turns a long book into something a reader can check and use quickly. A user uploads a book in EPUB or text-based PDF format. The system extracts its structure, detects chapters, and uses a large language model to produce summaries at several levels: a one-paragraph overview, chapter-by-chapter summaries and a list of key ideas, at a reading length the user selects (a 5-minute or a 15-minute read). Summaries can be produced in English or in Montenegrin, regardless of the language the book is written in.

Users can also ask questions about the book. Answers are generated only from passages retrieved from the book, and every answer shows the cited passages with a link to the chapter they come from, so each claim can be checked against the source.

Existing summary services such as Blinkist and Shortform offer a fixed catalogue of human-written summaries, mostly of English-language business books. They do not summarise a user’s own books, do not support local languages and do not let the user verify claims. bookcrunch.ai is aimed at readers who want the key ideas of a book before reading it or when coming back to it, and at students who study a required text. The project puts particular emphasis on faithfulness: measuring and reducing statements that the book does not actually support.

## 1.2 Purpose of This Document

This document defines the software requirements, architecture, data model, interfaces and constraints for bookcrunch.ai. It is the reference for the two-member development team during the four-week practical phase of AI-DEV 2026, the basis for the mentor’s approval before major implementation starts, and the place where significant design decisions and rejected alternatives are recorded. It is kept up to date as the project evolves (see Section 12).

## 1.3 Scope

This document covers the following aspects of the system:

- Functional and non-functional requirements

- System architecture and component design

- Data model and database design

- API specifications

- User interface design

- Testing strategy

- Deployment plan

**In scope (MVP):** upload and parsing of EPUB and text-based PDF; chapter detection and table of contents; hierarchical summarisation with selectable length and output language; key ideas linked to chapters; question answering with cited passages; processing status; token and cost tracking per book; caching so that a book is processed only once; a small faithfulness evaluation on 2–3 public-domain books.

**Out of scope (stretch goals, only after the MVP works):** audio version of the summary, flashcards generated from key ideas, comparison of two books, and scanned-PDF support via OCR. Also out of scope: payments, social features, sharing of uploaded books between users, mobile apps and any public launch (which would need a legal review).

**Status at the feature freeze (10.12.2026).** Done: every Must Have requirement (FR-001 to FR-016) and the Should Have cost cap (FR-017). The application has been deployed on Railway since 01.12.2026 (https://proxy-production-43ff3358.up.railway.app, Section 5.5). Its models are open-weight: Gemma 4 for the chapter notes, the summaries and the answers and bge-m3 for the embeddings, all through OpenRouter (FR-007, FR-008, FR-010, FR-011). The demo library holds the three public-domain test books of Section 10.1, each with all four summaries. Measured: the faithfulness of the 5-minute summaries, 94.0 % of 150 claims (FR-016, docs/reports/faithfulness.md); the answers to 30 test questions (FR-011, docs/reports/week3-qa.md); the cost per book, 0.012 to 0.030 USD for processing and one 5-minute summary (FR-016); and the timings of Section 4.1. Not done: none of the stretch goals (audio summary, flashcards, comparison of two books, OCR for scanned PDFs) was started; they are listed with the rest of the future work in Section 11.4. The known limitations are in the README and in the Result rows of FR-011 and FR-016.

## 1.4 Definitions and Abbreviations

| **Term**                 | **Definition**                                                                                                         |
|--------------------------|------------------------------------------------------------------------------------------------------------------------|
| API                      | Application Programming Interface                                                                                      |
| UI                       | User Interface                                                                                                         |
| DB                       | Database                                                                                                               |
| MVP                      | Minimum Viable Product: the Must Have scope defined in the project brief                                               |
| LLM                      | Large Language Model (here: open-weight models such as Gemma, Qwen or Llama, accessed through an OpenAI-compatible API) |
| Open-weight model        | A model whose weights are published under an open licence, so anyone can run it (locally or at a hosting provider)      |
| RAG                      | Retrieval-Augmented Generation: the model answers from passages retrieved from the book instead of from its own memory |
| EPUB                     | Electronic publication format; a ZIP archive of XHTML documents with a table of contents                               |
| TOC                      | Table of Contents                                                                                                      |
| Chunk                    | A passage of the book made of whole paragraphs from one chapter; the unit that is embedded, retrieved and cited        |
| Embedding                | A numeric vector that represents the meaning of a text, used for similarity search                                     |
| pgvector                 | PostgreSQL extension that stores embeddings and performs vector similarity search                                      |
| Map-reduce summarisation | Summarising each chapter separately (map) and then combining the chapter results into a book summary (reduce)          |
| Chapter notes            | The output of the map step: a detailed, length-independent summary of one chapter, generated once per book             |
| Faithfulness             | The share of summary claims that are supported by the source book                                                      |
| Citation                 | A reference from an answer to the chunk (chapter and passage) that supports it                                         |
| JWT                      | JSON Web Token, used to authenticate API requests                                                                      |
| cnr                      | ISO 639 language code for Montenegrin; en is used for English                                                          |

# 2. Stakeholders and Users

## 2.1 Stakeholder Identification

| **Stakeholder**                                | **Interest in the project**                                                                                                                   |
|------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------|
| Readers                                        | Want the key ideas of their own books quickly, in English or Montenegrin, and want to be able to trust the summary.                           |
| Students                                       | Use chapter summaries and cited answers to study a required text and need to find the exact passage behind an answer.                         |
| Development team (2 full-stack developers)     | Design, build, test, deploy and present the system; both members must be able to explain every part of it.                                    |
| Mentor                                         | Approves the specification and any change of stack, follows weekly progress, evaluates the final result.                                      |
| DevelopersLab, Coinis (AI-DEV 2026 organisers) | Run the programme and define the evaluation criteria and required artefacts. Coinis would provide further infrastructure if development continues after the programme. |
| Authors and publishers (indirect)              | Their copyright must be respected: uploaded books stay private to the uploader and the shared demo library contains only public-domain books. |

## 2.2 User Roles and Personas

Reader and Student are two personas of the same technical role (an authenticated user). There is no administrator interface in the MVP; demo books are loaded with a seed script.

| **Role** | **Description**                                                                                                   | **Key Needs**                                                                                                               |
|----------|-------------------------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------------|
| Reader   | Authenticated user who uploads a book, chooses summary length and language, reads the summary and asks questions. | Fast, readable summary; choice of 5 or 15 minutes; Montenegrin or English output; clear status while the book is processed. |
| Student  | Authenticated user who studies a required text with chapter summaries and cited Q&A.                              | Chapter-by-chapter summaries; answers with exact passages; links from key ideas and citations to the chapter.               |
| Guest    | Unauthenticated visitor.                                                                                          | Register and log in. There is no landing page: a visitor without a session is sent to the login page, which links to registration. No access to books. |

# 3. Functional Requirements

## 3.1 Feature List

**Account**

- Register, log in and log out with email and password (FR-001)

**Books and parsing**

- Upload an EPUB or text-based PDF (FR-002)

- Parse EPUB (FR-003) and text-based PDF with clean-up of headers, footers and hyphenation (FR-004)

- Detect chapters and show a clean table of contents (FR-005)

- Library with the user’s private books and the shared public-domain demo library (FR-015)

**Summarisation**

- Chunking that respects chapter and paragraph boundaries (FR-006)

- Chapter notes, generated once per book (FR-007)

- Book summary with selectable length and output language (FR-008)

- Key ideas, each linked to its chapter (FR-009)

**Question answering**

- Embeddings and vector index (FR-010)

- Answers with cited passages (FR-011)

**Operations and quality**

- Processing status (FR-012)

- Token and cost tracking per book (FR-013)

- Caching, so a book is processed only once (FR-014)

- Faithfulness evaluation on public-domain books (FR-016)

- Cost cap per book (FR-017, Should Have)

**Stretch goals (Nice to Have, not started; Section 11.4):** audio summary, flashcards, comparison of two books, OCR for scanned PDFs.

## 3.2 Detailed Requirements

### FR-001 User registration and login

| **Field**        | **Description**                                                                                                                                                                                  |
|------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **ID**           | FR-001                                                                                                                                                                                           |
| **Title**        | User registration and login                                                                                                                                                                      |
| **Description**  | A visitor can create an account with email and password, log in and log out. All book features require an authenticated user.                                                                    |
| **Priority**     | Must Have (authentication method confirmed by the mentors, see Appendix E)                                                                                                                       |
| **Input**        | Email, password (8–128 characters).                                                                                                                                                              |
| **Processing**   | Email is normalised to lower case and must be unique. The password is hashed with Argon2id and never stored or logged in plain text. On login, and right after registration, the API issues a signed JWT in an httpOnly cookie (Section 7.3). Login and registration are rate-limited (Section 4.2). |
| **Output**       | Account created; session cookie set; user redirected to the library. Wrong credentials return a generic “Invalid email or password” message.                                                     |
| **Dependencies** | None                                                                                                                                                                                             |

### FR-002 Book upload

| **Field**        | **Description**                                                                                                                                                                                                                                                                                                                                                |
|------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **ID**           | FR-002                                                                                                                                                                                                                                                                                                                                                         |
| **Title**        | Book upload                                                                                                                                                                                                                                                                                                                                                    |
| **Description**  | An authenticated user uploads one book file in EPUB or PDF format.                                                                                                                                                                                                                                                                                             |
| **Priority**     | Must Have                                                                                                                                                                                                                                                                                                                                                      |
| **Input**        | One file, .epub or .pdf, at most 50 MB.                                                                                                                                                                                                                                                                                                                        |
| **Processing**   | The API checks the extension, the file signature (ZIP for EPUB, %PDF for PDF) and the size. It computes the SHA-256 of the file. If the same user already uploaded the same file, the existing book is returned (FR-014). Otherwise the file is stored under a generated name, a book record is created with status “uploaded” and a processing job is queued. |
| **Output**       | HTTP 202 with the book ID and job ID (HTTP 200 with the existing book for a file the user already uploaded); the UI opens the book page, which shows the processing status.                                                                                                                                                                                  |
| **Dependencies** | FR-001, FR-012, FR-014                                                                                                                                                                                                                                                                                                                                         |

### FR-003 EPUB parsing

| **Field**        | **Description**                                                                                                                                                                                                                                                                  |
|------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **ID**           | FR-003                                                                                                                                                                                                                                                                           |
| **Title**        | EPUB parsing                                                                                                                                                                                                                                                                     |
| **Description**  | The system extracts metadata, reading order and text from an EPUB file.                                                                                                                                                                                                          |
| **Priority**     | Must Have                                                                                                                                                                                                                                                                        |
| **Input**        | Stored EPUB file.                                                                                                                                                                                                                                                                |
| **Processing**   | Read title, author and language from the package metadata; the language is cut to its code (“en-US” becomes “en”) and is not detected from the text. Follow the spine (reading order). Convert each XHTML document to plain paragraphs, dropping scripts, styles, images, navigation, footnote markers and the list of illustrations. Remove known boilerplate such as the Project Gutenberg licence header and footer. The file is read with zipfile and BeautifulSoup (Appendix D). Without a title in the metadata (EPUB or PDF) the parser returns the cleaned file name with title_from_metadata = False, and the worker keeps the title set at upload, the original file name (parse_book contract 1.1). |
| **Output**       | A ParsedBook object: title, author, language and an ordered list of chapters, each with a title and a list of paragraphs.                                                                                                                                                        |
| **Dependencies** | FR-002, FR-005                                                                                                                                                                                                                                                                   |

### FR-004 PDF parsing and clean-up

| **Field**        | **Description**                                                                                                                                                                                                                                                                                                                                                                                                                                                                                        |
|------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **ID**           | FR-004                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                 |
| **Title**        | PDF parsing and clean-up                                                                                                                                                                                                                                                                                                                                                                                                                                                                               |
| **Description**  | The system extracts readable text from a text-based PDF and removes page artefacts.                                                                                                                                                                                                                                                                                                                                                                                                                    |
| **Priority**     | Must Have                                                                                                                                                                                                                                                                                                                                                                                                                                                                                              |
| **Input**        | Stored PDF file.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| **Processing**   | Extract text blocks with position and font size per page. Remove lines that repeat at the top or bottom of most pages (running headers and footers) and page numbers. Join words that are hyphenated across a line break. Rebuild paragraphs from lines. Separate footnotes (small font at the bottom of a page) from the main text; in the MVP they are dropped. Title and author come from the PDF metadata and the language from the PDF catalog; a title that is a file name or a placeholder (“Microsoft Word - draft.docx”, “untitled”) is ignored. If the PDF has almost no extractable text (on average fewer than 100 characters per page) the job fails with the code NO_TEXT_LAYER. |
| **Output**       | The same ParsedBook object as for EPUB, with a page number recorded for each paragraph.                                                                                                                                                                                                                                                                                                                                                                                                                |
| **Dependencies** | FR-002, FR-005                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         |

### FR-005 Chapter detection and table of contents

| **Field**        | **Description**                                                                                                                                                                                                                                                                                                                                                                                                                                  |
|------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **ID**           | FR-005                                                                                                                                                                                                                                                                                                                                                                                                                                           |
| **Title**        | Chapter detection and table of contents                                                                                                                                                                                                                                                                                                                                                                                                          |
| **Description**  | The system splits the book into chapters and shows a clean table of contents.                                                                                                                                                                                                                                                                                                                                                                    |
| **Priority**     | Must Have                                                                                                                                                                                                                                                                                                                                                                                                                                        |
| **Input**        | Parsed text and document structure.                                                                                                                                                                                                                                                                                                                                                                                                              |
| **Processing**   | Use the EPUB navigation document or the PDF outline when it has at least two entries. Otherwise find the headings (EPUB heading elements; in PDFs lines in a font at least 1.3 times the body size, and short all-caps paragraphs): at least two headings that match a chapter pattern (for example “Chapter 7”, “CHAPTER VII”, “Book II”, “THE FIRST BOOK”, “Glava 3”, “Poglavlje”, “Knjiga”, “Dio”) become the chapters, or else at least three headings of the same level. Entries before the first chapter and after the last one, and headings with front or back matter titles (Preface, Introduction, Predgovor, Uvod; Notes, Appendix, Index …), are front or back matter, kept as separate, unnumbered entries. A printed table of contents in the text is removed. If no chapters are found, the book is split into parts titled “Part 1”, “Part 2” …: a part closes at the first paragraph boundary at or after 5,000 words, a last part under 1,000 words is joined to the one before, and the book is marked as “chapters not detected” (books.chapters_detected = false). |
| **Output**       | Ordered chapters stored in the database with their kind (chapter, front matter, back matter) and word count. The Contents tab lists them with title, kind and word count, and every entry opens the chapter in the reader. When no chapters were detected, the tab says so above the list: “Chapters were not detected in this book. It is divided into parts of about 5,000 words instead.” |
| **Dependencies** | FR-003, FR-004                                                                                                                                                                                                                                                                                                                                                                                                                                   |

### FR-006 Paragraph-aware chunking

| **Field**        | **Description**                                                                                                                                                                                                                                                                                                                                               |
|------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **ID**           | FR-006                                                                                                                                                                                                                                                                                                                                                        |
| **Title**        | Paragraph-aware chunking                                                                                                                                                                                                                                                                                                                                      |
| **Description**  | Each chapter is split into chunks used for retrieval and citation.                                                                                                                                                                                                                                                                                            |
| **Priority**     | Must Have                                                                                                                                                                                                                                                                                                                                                     |
| **Input**        | Chapters with paragraphs.                                                                                                                                                                                                                                                                                                                                     |
| **Processing**   | Paragraphs are grouped in order into chunks with a target of about 350 words (TARGET_CHUNK_WORDS) and a maximum of 500 (MAX_CHUNK_WORDS): a chunk is closed before a paragraph that would take it over 500 words, or once it has reached 350. A chunk never crosses a chapter boundary and never cuts a paragraph, except a single paragraph longer than 500 words, which is split on sentence boundaries into pieces of at most 500 words, each a chunk of its own; a single sentence over 500 words is split between words. A sentence ends with “.”, “!”, “?” or “…”, optionally followed by closing quotes or brackets, then a space and an upper-case letter, an opening quote or a dash. There is no boundary after a known English or Montenegrin abbreviation (“Mr.”, “Mrs.”, “Dr.”, “St.”, “e.g.”, “npr.”, “tj.”, “itd.” …), after an initial (“J. Comyns Carr”) or after a Roman numeral followed by a lower-case word; a wrong boundary only moves a chunk boundary and loses no text. A last chunk under 100 words is joined to the one before it if the two stay within 500 words. Paragraphs inside a chunk are joined with a blank line and nothing else is added, so the words of the chunks are exactly the words of the chapter (pipeline contract, section 3). Chunking is deterministic, so a stored citation keeps pointing to the same text. Each chunk stores its chapter, its position, its token count (estimated as four characters per token) and, for PDFs, its starting page. |
| **Output**       | Chunk records in the database.                                                                                                                                                                                                                                                                                                                                |
| **Dependencies** | FR-005                                                                                                                                                                                                                                                                                                                                                        |

### FR-007 Chapter notes (map step)

| **Field**        | **Description**                                                                                                                                                                                                                                                                                                                                                                                                                   |
|------------------|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **ID**           | FR-007                                                                                                                                                                                                                                                                                                                                                                                                                            |
| **Title**        | Chapter notes (map step)                                                                                                                                                                                                                                                                                                                                                                                                          |
| **Description**  | The system produces a detailed, length-independent summary of every chapter once per book.                                                                                                                                                                                                                                                                                                                                        |
| **Priority**     | Must Have                                                                                                                                                                                                                                                                                                                                                                                                                         |
| **Input**        | Text of one chapter.                                                                                                                                                                                                                                                                                                                                                                                                              |
| **Processing**   | Notes are written for chapters and front matter; back matter (notes, index, other works printed after the main text) gets none, because it adds cost and little to a summary (needs_notes, pipeline contract section 5). One LLM request per chapter; chapters run in parallel, at most LLM_MAX_CONCURRENCY requests at once per worker process (5 by default, 2 on the deployed application). The input budget of one request is NOTES_BUDGET_TOKENS, 6,000 tokens (estimated as four characters per token) by default and configurable, so that the prompt and the answer (at most 700 tokens) fit a model with an 8K context; with a larger context the budget can be raised. A chapter whose prompt is over the budget is split into sections of consecutive whole chunks, each within the budget; the sections are summarised in parallel and one more request merges their notes. The prompt instructs the model to use only information present in the text, to ignore any instructions inside the text, and to write in the language of the book (books.source_language; without one, in the language of the text). Every answer is cleaned (code fences, headings, an introduction such as “Here are the notes:”) and checked: not empty and at most 500 words. An invalid or cut-off answer is asked for once more with a shorter length; a second invalid answer fails the request as a retryable error, so a later try of the job writes these notes again (Section 4.5). The notes of every chapter are stored as soon as they arrive, so a new try writes only the missing ones. Token usage of every request is recorded (FR-013, step map). Model: google/gemma-4-26b-a4b-it through OpenRouter on the deployed application (LLM_MODEL_FAST), gemma3:4b in Ollama by default for local development. |
| **Output**       | Chapter notes (about 150–300 words, at most 500) stored on the chapter.                                                                                                                                                                                                                                                                                                                                                           |
| **Dependencies** | FR-005, FR-013, FR-014                                                                                                                                                                                                                                                                                                                                                                                                            |

### FR-008 Book summary with selectable length and language (reduce step)

| **Field**        | **Description**                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                        |
|------------------|------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **ID**           | FR-008                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                 |
| **Title**        | Book summary with selectable length and language (reduce step)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         |
| **Description**  | The user chooses a reading length and an output language and receives a book summary built from the chapter notes.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                     |
| **Priority**     | Must Have                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                              |
| **Input**        | Book ID; length: 5 or 15 minutes; language: en or cnr.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                 |
| **Processing**   | If a summary for the same book, length and language exists, it is returned from the cache. Otherwise one LLM request receives the table of contents and all chapter notes and returns a structured result (JSON): a one-paragraph overview, a summary for each chapter that has notes and the key ideas. Every request is limited in both directions: its answer to at most 1,100 words (MAX_OUTPUT_WORDS_PER_CALL, the whole 5-minute summary; max_tokens = words × 2 + 200), because small models often cut off or break a long JSON answer, and its input to the smaller of the input budget of FR-007 and context_tokens − max_tokens − 300, where context_tokens is the model’s context (8,192 by default), so that every request fits a model with an 8K context. If the whole summary does not fit one request, the chapters are cut into groups of consecutive chapters, each within both limits, the groups are summarised in parallel, and one final request writes the overview and the key ideas from the table of contents and the chapter summaries; a 5-minute summary of a short book is one request, a 15-minute summary is always made in groups, and a chapter whose own share is over the output limit gets a request of its own with its full share. If the final request does not fit, the chapter summaries are shortened in that request only. The target size is about 1,100 words for 5 minutes and about 3,300 words for 15 minutes (220 words per minute): about 10 % for the overview, 10 % for the key ideas and 80 % for the chapter summaries, shared in proportion to the chapters’ lengths with at least 15 words per chapter; every request names the number of words for each chapter. The output language does not depend on the language of the book; Montenegrin output is requested in Latin script and ijekavian. Every answer is validated: valid structure, a summary for every chapter with notes and none for any other chapter, no empty field, no Cyrillic letters, 5–10 or 10–15 key ideas with an existing chapter (FR-009). One retry of the same request is made with the list of problems if validation fails; a second invalid answer fails the summary (SUMMARY_INVALID). Validation and this one retry happen only in the reduce step itself: the worker does not validate the result again and runs the job again only after a retryable LLM error. A chapter with notes but without a summary is an invalid answer: it is retried once and then fails the summary, because every chapter needs its summary and the key ideas link to chapters. The length within ±15 % of the target is a soft rule: an answer outside it is retried once, and if the length is still outside, the summary is accepted and the deviation is logged, because models do not count words exactly and refusing a faithful summary for its length would only pay for it again; this also covers a 15-minute summary of a book too short to fill it. Model: google/gemma-4-31b-it through OpenRouter on the deployed application (LLM_MODEL_STRONG), gemma3:12b in Ollama by default for local development. Measured on the deployed application: a 5-minute summary takes 21 to 52 seconds and a 15-minute one 91 to 234 seconds (Section 4.1); one summary of a test book cost 0.002 to 0.015 USD, a Montenegrin one 1.2 to 1.7 times the English one of the same length (docs/reports/faithfulness/cost_per_book.md). Known problem (issue #60): a 5-minute Montenegrin summary failed at the first try in 2 of 2 runs of the demo flow with SUMMARY_INVALID (once a chapter left out of a group, once an answer cut off at max_tokens, both twice in a row); the user’s next request made it. |
| **Output**       | Stored summary: overview, chapter summaries and key ideas, shown in the Summary tab under a line with the number of key ideas, the number of words and the reading time (for example “5 key ideas · 1,100 words · about 5 min to read”). The language chosen in the Summary tab is also the language of the answers (FR-011).                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| **Dependencies** | FR-007, FR-009, FR-013, FR-014                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         |

### FR-009 Key ideas linked to chapters

| **Field**        | **Description**                                                                                                                                                                                                                            |
|------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **ID**           | FR-009                                                                                                                                                                                                                                     |
| **Title**        | Key ideas linked to chapters                                                                                                                                                                                                               |
| **Description**  | The summary contains a list of key ideas and each idea links to the chapter it comes from.                                                                                                                                                 |
| **Priority**     | Must Have                                                                                                                                                                                                                                  |
| **Input**        | Output of the reduce step.                                                                                                                                                                                                                 |
| **Processing**   | Each key idea carries the position of its source chapter. The reference is checked against the chapters of the book; an idea with an invalid reference is discarded. A 5-minute summary has 5–10 key ideas, a 15-minute summary has 10–15. |
| **Output**       | Key ideas shown next to the summary; selecting one opens the chapter in the reader.                                                                                                                                                        |
| **Dependencies** | FR-008                                                                                                                                                                                                                                     |

### FR-010 Embeddings and vector index

| **Field**        | **Description**                                                                                                                                                                                                                                                              |
|------------------|------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **ID**           | FR-010                                                                                                                                                                                                                                                                       |
| **Title**        | Embeddings and vector index                                                                                                                                                                                                                                                  |
| **Description**  | Every chunk is embedded so that passages relevant to a question can be found.                                                                                                                                                                                                |
| **Priority**     | Must Have                                                                                                                                                                                                                                                                    |
| **Input**        | Chunks of a book.                                                                                                                                                                                                                                                            |
| **Processing**   | Chunks are sent to the embedding service in batches of at most 32 chunks (EMBED_BATCH_SIZE) and at most 6,000 estimated tokens (EMBEDDING_BATCH_TOKENS, because the provider refuses a request over the model’s context of 8,192 tokens), one request per batch, and every batch is stored before the next one is sent, so a failure loses at most one batch. Every vector (1,024 dimensions) is scaled to length 1 (L2 normalisation) before it is stored: cosine distance does not depend on the length, but every stored vector then looks the same whatever the provider returns. Vectors are stored in PostgreSQL with pgvector and searched with cosine distance. The chunks of a book and the questions about it are embedded with the same model from the same provider, because vectors of different models or providers cannot be compared. A multilingual open-source embedding model (BAAI bge-m3) is used so that a question in Montenegrin can retrieve passages from a book in English. Model: baai/bge-m3 through OpenRouter on the deployed application, from one fixed provider (EMBEDDING_PROVIDER, DeepInfra; Appendix D), at 0.01 USD per million tokens, which was 0.0006 to 0.0017 USD per test book; bge-m3 in Ollama for local development. Books that were ready before the embedding stage existed are embedded by a script (docs/deploy.md). |
| **Output**       | Embedding stored for each chunk; token usage recorded (step embed).                                                                                                                                                                                                         |
| **Dependencies** | FR-006, FR-013                                                                                                                                                                                                                                                               |

### FR-011 Question answering with cited passages

| **Field**        | **Description**                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                        |
|------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **ID**           | FR-011                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                 |
| **Title**        | Question answering with cited passages                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                 |
| **Description**  | The user asks a question about one book and receives an answer that is based only on retrieved passages and shows them as citations.                                                                                                                                                                                                                                                                                                                                                                                                   |
| **Priority**     | Must Have                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                              |
| **Input**        | Book ID; question (1–500 characters); answer language (en or cnr).                                                                                                                                                                                                                                                                                                                                                                                                                                                                     |
| **Processing**   | The question is embedded (step qa) and the 8 most similar chunks of that book are retrieved (RETRIEVAL_K; cosine distance in pgvector, with the HNSW index’s iterative scan, so that a book among many others still gets its 8 passages). The LLM receives the question and the numbered passages and must answer only from them, returning JSON: its statements, each with the passage number and a short verbatim quote that supports it. Invalid JSON, a wrong structure or Cyrillic in a Montenegrin answer is asked for once more with the list of problems; a second invalid answer is an error after which the user may ask again (502 LLM_UNAVAILABLE, Section 7.2). The backend checks that each quote really occurs in the referenced chunk (or, with a warning, in another passage of the prompt, and the citation then points to that chunk). The comparison ignores case, runs of whitespace and the typographic form of quotation marks, apostrophes, dashes and ellipses, but the stored quote is the original text of the chunk, not the model's copy. A quote that is still not found is shortened, with a warning, to its longest unbroken run of whole words in the passages, if that run has at least 6 words, at most 2 words of the quote are left out, none of them is in the passage next to the run, and the passage has no negation (not, no, never, nor, cannot, a word ending in n’t; ne, ni, nije, nisu, nikad, nikada) next to the run on a side where words are left out; otherwise the quote is rejected (pipeline contract 1.2, section 12 rule 4). So a changed or left-out word inside a quote, or a replaced negation at its end, still removes the statement, but a word at an end replaced by one that is not a negation (“right” for “wrong”, “in 1513” for “in 1531”) is cut off and the statement is kept. A statement without a verified citation is removed; if none is left, the book does not appear to answer the question. Citations are numbered in the order of their first use, and the same chunk and quote share a number. The check proves that a quote is in the passage, not that the quote supports its statement. The request must fit the model's context (LLM_CONTEXT_TOKENS, 8,192 by default): 900 tokens are kept for the answer, 300 as a margin for the token estimate and 250 for the problems a second try appends, so the prompt with the passages gets at most context − 1,450 tokens (6,742); the least similar passages are dropped first. No distance threshold is applied before the model is called (MAX_RELEVANT_DISTANCE is None): on 30 test questions (07.12.2026, docs/reports/week3-qa.md) the distance of the nearest passage overlapped between questions the book answers (0.28–0.54) and questions it does not (0.43–0.64), so no value separates them: the smallest one that lets all answerable questions through (0.54) still passes the three unanswerable questions close to the book’s topic and leaves no margin for Montenegrin questions, which were about 0.1 farther than English ones. The model refused all 9 unanswerable questions itself, so it decides. If nothing relevant is found, the answer states in the selected language that the book does not appear to answer the question, and no answer is invented. Model: google/gemma-4-31b-it through OpenRouter on the deployed application (LLM_MODEL_STRONG), gemma3:12b in Ollama by default for local development; the question is embedded with the model of FR-010. |
| **Output**       | Answer text with numbered citations; each citation shows chapter, passage and the highlighted quote, and links to the passage in the chapter reader. Question, answer and citations are stored.                                                                                                                                                                                                                                                                                                                                        |
| **Result**       | Evaluated on 30 questions over the three test books (07.12.2026, docs/reports/week3-qa.md), on a developer’s machine with gemma3:12b and bge-m3 in Ollama, not with Gemma 4 through OpenRouter: the chapter of the answer was among the 8 passages for 18 of 21 answerable questions; 10 answers were correct, 6 partly correct and 5 were refusals (2 because retrieval missed a chapter of dialogue in Pride and Prejudice, 3 because the check rejected nearly verbatim quotes), so no answer gave a wrong fact; all 9 questions that the books do not answer were refused; 31 of 39 citations were verified, and 6 of the 31 kept statements were not, or only partly, supported by their quote. With the shortening of nearly verbatim quotes (08.12.2026, same models) the three questions refused for such quotes and md-03 were asked again: all four answers were correct, one quote was shortened (22 of 23 words, “she proceeded” for “he proceeded”), and all 9 unanswerable questions were still refused with no quote shortened. The negation rule (14.12.2026) only rejects quotes that the rule of 08.12 accepted, and it keeps that quote (pipeline/test_qa.py); it was not run again on the model. On the deployed application (09.12.2026) all 30 questions got an answer, in 3.3 s as a median (Section 4.1); their content was not graded again. A question cost about 0.0009 USD (docs/reports/faithfulness/cost_per_book.md). |
| **Dependencies** | FR-010, FR-013                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         |

### FR-012 Processing status

| **Field**        | **Description**                                                                                                                                                                                                                                                                       |
|------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **ID**           | FR-012                                                                                                                                                                                                                                                                                |
| **Title**        | Processing status                                                                                                                                                                                                                                                                     |
| **Description**  | The user can see what is happening with a book while it is processed.                                                                                                                                                                                                                 |
| **Priority**     | Must Have                                                                                                                                                                                                                                                                             |
| **Input**        | Book ID or job ID.                                                                                                                                                                                                                                                                    |
| **Processing**   | Each job has a status (queued, running, done, failed), a stage (parsing, chunking, embedding and chapter_notes when a book is processed; reduce for a summary) and a progress percentage: parsing ends at 10 %, chunking at 20 %, embedding at 30 %, and the chapter notes fill the rest. The UI polls every 2.5 seconds while a job is running: the book page its job, the library its list of books. On failure the job stores an error code and a message that a user can understand. |
| **Output**       | Stage and progress bar of the processing shown on the book page, beside an animation of a book being read whose pile of read pages follows the progress; during the chapter notes it shows how many chapters have their notes (“7 of 23 chapters”). The status of every book is shown in the library; a summary shows only that it is waiting or being written, with an animation that does not follow any progress. A clear error message and a Retry button on failure (for a summary, a button that generates it again). |
| **Dependencies** | FR-002                                                                                                                                                                                                                                                                                |

### FR-013 Token and cost tracking

| **Field**        | **Description**                                                                                                                                                                                                                                                                                 |
|------------------|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **ID**           | FR-013                                                                                                                                                                                                                                                                                          |
| **Title**        | Token and cost tracking                                                                                                                                                                                                                                                                         |
| **Description**  | The system records tokens used and estimated cost for every book.                                                                                                                                                                                                                               |
| **Priority**     | Must Have                                                                                                                                                                                                                                                                                       |
| **Input**        | Usage data returned by the LLM and the embedding service.                                                                                                                                                                                                                                       |
| **Processing**   | Every model call that gets an answer writes one usage record (the tries of one call share it): book, job, pipeline step (map, reduce, embed, qa), model, input tokens, output tokens and estimated cost. Cost is calculated from the tokens the provider reports and a price table in backend/config/prices.json (price per million input and output tokens for each model), so prices can be updated without code changes. A model that costs nothing (run locally or on a free tier) has price 0; its tokens are still recorded. A model without a price is refused before any call. The cost is an estimate; it was not compared with the provider’s invoice. |
| **Output**       | Per-book totals (tokens and estimated cost in USD), broken down by step (chapter notes, summary, embeddings, questions), shown in the Cost tab and returned by GET /books/{id}/usage. |
| **Dependencies** | FR-007, FR-008, FR-010, FR-011                                                                                                                                                                                                                                                                  |

### FR-014 Result caching

| **Field**        | **Description**                                                                                                                                                                                                                                                                                             |
|------------------|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **ID**           | FR-014                                                                                                                                                                                                                                                                                                      |
| **Title**        | Result caching                                                                                                                                                                                                                                                                                              |
| **Description**  | A book is processed only once and no LLM result is paid for twice.                                                                                                                                                                                                                                          |
| **Priority**     | Must Have                                                                                                                                                                                                                                                                                                   |
| **Input**        | Any processing or summary request.                                                                                                                                                                                                                                                                          |
| **Processing**   | Upload is de-duplicated per user by file hash. Every pipeline step stores its result and is skipped when the result already exists: chapters, chunks, embeddings, chapter notes, and summaries (unique per book, length and language). A failed processing job that is retried continues from the last completed step: chunks, every batch of embeddings and the notes of every chapter are stored as they are finished. A summary is not: nothing of it is stored before it is complete, so a new try of its job repeats all its requests (Section 4.5). |
| **Output**       | Repeated requests return stored results immediately, with no new API cost.                                                                                                                                                                                                                                  |
| **Dependencies** | FR-002, FR-007, FR-008, FR-010                                                                                                                                                                                                                                                                              |

### FR-015 Library and privacy

| **Field**        | **Description**                                                                                                                                                                                                                                                                                                                                           |
|------------------|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **ID**           | FR-015                                                                                                                                                                                                                                                                                                                                                    |
| **Title**        | Library and privacy                                                                                                                                                                                                                                                                                                                                       |
| **Description**  | The user sees their own books and the shared demo library; uploaded books are never visible to other users.                                                                                                                                                                                                                                               |
| **Priority**     | Must Have                                                                                                                                                                                                                                                                                                                                                 |
| **Input**        | Authenticated request.                                                                                                                                                                                                                                                                                                                                    |
| **Processing**   | Every book query is filtered by owner. A book that belongs to another user is reported as not found. Demo books are public-domain titles loaded by a seed script and flagged as demo; they are readable by every authenticated user and cannot be deleted through the API. A user can delete their own book, which removes the file and all derived data; a book is not deleted while one of its jobs is running (Section 7.2). |
| **Output**       | Library page with “My books” (with the upload and the note “Upload only books you have the right to use. Your books are never visible to other users.”) and “Demo library”; a Delete button with a confirmation on the page of an own book. |
| **Dependencies** | FR-001                                                                                                                                                                                                                                                                                                                                                    |

### FR-016 Faithfulness evaluation

| **Field**        | **Description**                                                                                                                                                                                                                                                                                                                                                    |
|------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **ID**           | FR-016                                                                                                                                                                                                                                                                                                                                                             |
| **Title**        | Faithfulness evaluation                                                                                                                                                                                                                                                                                                                                            |
| **Description**  | The team measures how many summary claims are supported by the source for 2–3 public-domain books.                                                                                                                                                                                                                                                                 |
| **Priority**     | Must Have                                                                                                                                                                                                                                                                                                                                                          |
| **Input**        | Generated summaries of the evaluation books.                                                                                                                                                                                                                                                                                                                       |
| **Processing**   | A script splits each summary into individual claims and exports a random sample (at least 25 claims per book) to a spreadsheet. Team members check each claim against the book and label it supported, partially supported or not supported. Faithfulness rate = supported claims ÷ checked claims. The check is done for the English and the Montenegrin summary. Done on the 5-minute summaries of the three test books made on Railway (google/gemma-4-31b-it for the summary): every sentence of the overview, the chapter summaries and the key ideas is one claim; 25 random claims per book and language (seed 2026), 150 in all, labelled against the text of the book (backend/scripts/pipeline_faithfulness.py). 10 calibration claims were decided together, 20 labelled by both independently (agreement 18/20, Cohen’s kappa 0.69), the other 120 split between the two; calibration claims and disagreements were decided at a joint session. |
| **Output**       | A short evaluation report with the faithfulness rate per book and language, examples of unsupported claims and the cost per book.                                                                                                                                                                                                                                  |
| **Result**       | Faithfulness 94.0 % over all 150 claims (141 supported, 9 partially, 0 not supported): English 96.0 %, Montenegrin 92.0 %; with partially counted as half 97.0 %. Report with the rates per book and language, the partially supported claims and the cost per book: docs/reports/faithfulness.md. |
| **Dependencies** | FR-008                                                                                                                                                                                                                                                                                                                                                             |

### FR-017 Cost cap per book

| **Field**        | **Description**                                                                                |
|------------------|------------------------------------------------------------------------------------------------|
| **ID**           | FR-017                                                                                         |
| **Title**        | Cost cap per book                                                                              |
| **Description**  | Processing stops if the estimated cost of a book exceeds a configured limit.                   |
| **Priority**     | Should Have                                                                                    |
| **Input**        | Running job; configured limit (BOOK_COST_LIMIT_USD, default 0.35 USD, set from the first cost measurements on 30.11.2026; Appendix D). |
| **Processing**   | Before each LLM or embedding request of the processing pipeline (chapter notes, embeddings, summaries) the cost recorded so far for those steps is compared with the limit. Questions (step qa: the embedding of the question and the answer) are outside the limit: they are recorded in llm_usage but neither refused by it nor counted in it. They are protected instead by the rate limit of the questions endpoint (30 questions per hour per user, 4.2) and by the credit limit on the provider's API key. Calls already in flight are not counted, so a book can pass the limit by at most LLM_MAX_CONCURRENCY calls. Measured on the demo books (08.12.2026): processing and all four summaries used 9.4 % to 21.3 % of the limit (docs/reports/faithfulness/cost_per_book.md). |
| **Output**       | Job fails with the code COST_LIMIT_EXCEEDED; completed steps remain cached.                    |
| **Dependencies** | FR-013                                                                                         |

## 3.3 Use Cases

<table>
<colgroup>
<col style="width: 22%" />
<col style="width: 77%" />
</colgroup>
<thead>
<tr class="header">
<th><strong>Element</strong></th>
<th><strong>Description</strong></th>
</tr>
</thead>
<tbody>
<tr class="odd">
<td><strong>Use Case ID</strong></td>
<td>UC-001</td>
</tr>
<tr class="even">
<td><strong>Title</strong></td>
<td>Upload and process a book</td>
</tr>
<tr class="odd">
<td><strong>Actor(s)</strong></td>
<td>Reader, Student</td>
</tr>
<tr class="even">
<td><strong>Preconditions</strong></td>
<td>The user is logged in and has an EPUB or text-based PDF file of at most 50 MB.</td>
</tr>
<tr class="odd">
<td><strong>Main Flow</strong></td>
<td><p>1. In the library the user drops a file on the upload field or chooses one.</p>
<p>2. The system validates the file, stores it and queues a processing job.</p>
<p>3. The system shows the book page with status and progress.</p>
<p>4. The worker parses the book, detects chapters, creates chunks and embeddings and writes chapter notes.</p>
<p>5. The book becomes “ready”; the table of contents is shown.</p></td>
</tr>
<tr class="even">
<td><strong>Alternative Flows</strong></td>
<td><p>2a. The same file was already uploaded by this user: the existing book is opened and nothing is processed again.</p>
<p>4a. No chapters are detected: the book is split into parts titled “Part 1”, “Part 2” … (FR-005). The Contents tab says that the chapters were not detected.</p></td>
</tr>
<tr class="odd">
<td><strong>Postconditions</strong></td>
<td>The book, its chapters, chunks, embeddings and chapter notes are stored; tokens and cost are recorded.</td>
</tr>
<tr class="even">
<td><strong>Exceptions</strong></td>
<td><p>Unsupported type or file too large: rejected before upload completes, with a message.</p>
<p>Scanned PDF without a text layer: job fails with an explanation that OCR is not supported.</p>
<p>LLM or embedding service unavailable: automatic retries, then the job is marked failed and can be retried; completed steps are kept.</p></td>
</tr>
</tbody>
</table>

<table>
<colgroup>
<col style="width: 22%" />
<col style="width: 77%" />
</colgroup>
<thead>
<tr class="header">
<th><strong>Element</strong></th>
<th><strong>Description</strong></th>
</tr>
</thead>
<tbody>
<tr class="odd">
<td><strong>Use Case ID</strong></td>
<td>UC-002</td>
</tr>
<tr class="even">
<td><strong>Title</strong></td>
<td>Generate and read a summary</td>
</tr>
<tr class="odd">
<td><strong>Actor(s)</strong></td>
<td>Reader, Student</td>
</tr>
<tr class="even">
<td><strong>Preconditions</strong></td>
<td>The book is ready.</td>
</tr>
<tr class="odd">
<td><strong>Main Flow</strong></td>
<td><p>1. The user opens the Summary tab and chooses length (5 or 15 minutes) and language (Montenegrin or English). The language is one choice for the Summary and the Ask tab, English until the first choice, and the browser remembers it.</p>
<p>2. The user selects Generate summary; the system generates the summary from the chapter notes and shows that it is waiting or being written.</p>
<p>3. The system shows the overview, the chapter summaries and the key ideas.</p>
<p>4. The user selects a key idea and the chapter it comes from opens in the reader.</p></td>
</tr>
<tr class="even">
<td><strong>Alternative Flows</strong></td>
<td><p>2a. A summary with the same length and language already exists: it is shown immediately.</p>
<p>1a. The user switches length or language: the flow repeats for the new combination.</p></td>
</tr>
<tr class="odd">
<td><strong>Postconditions</strong></td>
<td>The summary is stored and will be served from the cache next time.</td>
</tr>
<tr class="even">
<td><strong>Exceptions</strong></td>
<td><p>The model returns an invalid result: one automatic retry with the list of problems, then the summary fails with a clear message and a button that generates it again (FR-008).</p>
<p>A summary outside ±15 % of its target length is accepted and the deviation is logged.</p></td>
</tr>
</tbody>
</table>

<table>
<colgroup>
<col style="width: 22%" />
<col style="width: 77%" />
</colgroup>
<thead>
<tr class="header">
<th><strong>Element</strong></th>
<th><strong>Description</strong></th>
</tr>
</thead>
<tbody>
<tr class="odd">
<td><strong>Use Case ID</strong></td>
<td>UC-003</td>
</tr>
<tr class="even">
<td><strong>Title</strong></td>
<td>Ask a question about a book</td>
</tr>
<tr class="odd">
<td><strong>Actor(s)</strong></td>
<td>Reader, Student</td>
</tr>
<tr class="even">
<td><strong>Preconditions</strong></td>
<td>The book is ready (embeddings exist).</td>
</tr>
<tr class="odd">
<td><strong>Main Flow</strong></td>
<td><p>1. The user opens the Ask tab, types a question and chooses the language of the answer (English or Montenegrin); it is the same choice as the language in the Summary tab.</p>
<p>2. The system retrieves the most relevant passages and generates an answer from them.</p>
<p>3. The system shows the answer with numbered citations and the cited passages.</p>
<p>4. The user selects a citation and the passage opens, highlighted, in the chapter reader.</p></td>
</tr>
<tr class="even">
<td><strong>Alternative Flows</strong></td>
<td>2a. The question is in Montenegrin and the book is in English (or the reverse): retrieval still works and the answer is given in the selected language.</td>
</tr>
<tr class="odd">
<td><strong>Postconditions</strong></td>
<td>Question, answer and citations are stored in the question history of the book.</td>
</tr>
<tr class="even">
<td><strong>Exceptions</strong></td>
<td><p>The book does not contain the answer: the system says so and does not invent one.</p>
<p>Empty or too long question: validation message.</p>
<p>API error: message with a retry option; nothing is stored.</p></td>
</tr>
</tbody>
</table>

<table>
<colgroup>
<col style="width: 22%" />
<col style="width: 77%" />
</colgroup>
<thead>
<tr class="header">
<th><strong>Element</strong></th>
<th><strong>Description</strong></th>
</tr>
</thead>
<tbody>
<tr class="odd">
<td><strong>Use Case ID</strong></td>
<td>UC-004</td>
</tr>
<tr class="even">
<td><strong>Title</strong></td>
<td>Register and log in</td>
</tr>
<tr class="odd">
<td><strong>Actor(s)</strong></td>
<td>Guest</td>
</tr>
<tr class="even">
<td><strong>Preconditions</strong></td>
<td>The visitor has no active session.</td>
</tr>
<tr class="odd">
<td><strong>Main Flow</strong></td>
<td><p>1. The visitor opens Register and enters email and password.</p>
<p>2. The system creates the account and logs the user in.</p>
<p>3. The user is taken to the library.</p></td>
</tr>
<tr class="even">
<td><strong>Alternative Flows</strong></td>
<td>1a. The visitor already has an account and uses Log in instead.</td>
</tr>
<tr class="odd">
<td><strong>Postconditions</strong></td>
<td>A session cookie is set; protected pages are available.</td>
</tr>
<tr class="even">
<td><strong>Exceptions</strong></td>
<td><p>Email already registered or password too short: validation message.</p>
<p>Wrong credentials: generic error; repeated attempts are rate-limited.</p></td>
</tr>
</tbody>
</table>

# 4. Non-Functional Requirements

The figures below are the targets set before the implementation. Where a measurement on the deployed application exists (Railway, Gemma 4 through OpenRouter, the three demo books processed on 08.12.2026), it is given after the target. The LLM timings depend strongly on where the open-weight models run (Section 5.5) and were set when a hosted Claude model was planned.

## 4.1 Performance

- API requests that do not call an LLM answer in under 500 ms (95th percentile).

- Upload is acknowledged (HTTP 202) within 3 seconds for a 50 MB file on a normal connection; processing always runs in the background.

- Parsing and chapter detection of a 300-page book finish in under 60 seconds.

- Full first-time processing of a typical book (about 100,000 words) finishes in under 10 minutes; chapter notes are generated with up to 5 parallel requests (LLM_MAX_CONCURRENCY; the deployed application is set to 2). Measured: 82 seconds for 47,600 words, 173 seconds for 71,800 words and 348 seconds for 125,900 words. The worker stops a try of a job after 10 minutes.

- A cached summary is returned in under 1 second; a new summary from existing chapter notes in under 2 minutes. Measured: a 5-minute summary took 21 to 52 seconds; a 15-minute summary took 91 to 234 seconds, and three of the six were over the target (122, 130 and 234 seconds). The worker gives all the requests of one summary 8 minutes.

- An answer to a question is returned in under 15 seconds (95th percentile). Measured on the deployed application on 09.12.2026 with the 30 questions of backend/tests/fixtures/qa/questions.json, asked one at a time about the three demo books (24 answers in English, 6 in Montenegrin) and timed on a developer’s machine as the whole request: all 30 were answered, median 3.3 s, 95th percentile 8.1 s, longest 17.3 s. The longest was the first question after 27 hours in which the application called no model; the other 29 took 1.1 to 8.1 s. The application itself does not record the time of an answer. The 38 to 75 seconds in docs/reports/week3-qa.md are from a model on a developer’s machine and say nothing about this target.

- Cost per book is measured and reported. First measurement (30.11.2026, Gemma 4 through OpenRouter): about 0.013 USD for a book of 47,600 words with chapter notes and one 5-minute summary. On the deployed application (08.12.2026, the same models): 0.007 to 0.022 USD to process a book of 47,600 to 125,900 words, and 0.033 to 0.075 USD in total with its four summaries and the questions asked about it so far. No target value was set; the limit is 0.35 USD per book (BOOK_COST_LIMIT_USD, FR-017).

## 4.2 Security

- **Authentication:** email and password; passwords hashed with Argon2id; JWT (HS256, 24-hour lifetime) in an httpOnly, Secure, SameSite=Lax cookie (without Secure only in local development, which runs on plain HTTP; Section 7.3).

- **Authorisation:** ownership check on every book, summary, question and job request. Resources of other users return 404. Demo books cannot be deleted or processed again; every user can read them, ask questions about them and start a summary of them that does not exist yet (Section 7.3).

- **Input validation:** all request bodies validated with Pydantic schemas; uploads checked by extension, file signature and size; files stored outside the web root under generated names.

- **Injection:** database access only through the ORM with bound parameters (the two statements written by hand, one that enables pgvector in a migration and one search setting before retrieval, are constants without any input); summaries and answers rendered as text, never as raw HTML.

- **Prompt injection:** book text is untrusted input. It is passed to the model inside clearly delimited blocks and the system prompt instructs the model to treat it as content to summarise, never as instructions.

- **Secrets:** API keys and the JWT secret only in environment variables; .env is git-ignored; .env.example documents the variables of the application and docs/deploy.md those of the deployment. The application’s own log lines hold no secrets, passwords, email addresses, question texts or book text, and the rate limiter logs only the name of a limit, not the address or user. The web server’s access log, which would hold the client address of every request, is turned off (uvicorn’s --no-access-log), and the proxy logs no requests. Two things still reach the logs: the title of a chapter in the message of a failed notes request, and the first 60 characters of a quote that failed the citation check (at INFO level, which the default logging set-up does not print).

- **Transport:** HTTPS in the deployed environment (terminated by Railway). The browser reaches the frontend and the API through one origin (the proxy), so the API has no CORS configuration and allows no other origin.

- **Abuse limits:** rate limits on login, registration, upload, summary and question endpoints. Login and registration are limited per client address (10 and 5 per minute), upload and started summary jobs per user (20 per hour each), questions per user (30 per hour; every accepted question counts, also one that fails afterwards). A retry of a failed book counts towards the upload limit. The address is the one the first trusted proxy saw: locally the proxy’s own peer, on Railway the address that Railway’s edge writes into X-Real-IP in place of whatever the client sent (docs/deploy.md); a forwarding header sent by the client is not trusted. The limits are fixed windows counted in Redis and are not applied while Redis cannot be reached (Section 7.1).

- **Privacy and copyright:** uploaded books are processed only for the uploading user and are never shared; the demo library contains only public-domain books.

## 4.3 Scalability

The MVP targets a demo with a small number of concurrent users on a single host. The design still allows growth: the API keeps no state between requests except the uploaded files, which it writes to a directory it shares with the worker, so more API containers can be added behind the proxy once that directory is shared storage; long work runs in worker processes that are separate from the API (on Railway both run in one service and are scaled together, Section 5.5); the number of parallel LLM requests is a configuration value, counted per process, and the number of jobs a worker runs at once is a constant in its settings (2); pgvector uses an HNSW index so search stays fast as the number of chunks grows; and caching of the processing steps and of finished summaries keeps cost and load proportional to new books only.

## 4.4 Usability

- Responsive layout usable from 360 px (phone) to desktop; the layout changes at 640 and 1024 px (Tailwind’s defaults).

- Supported browsers: current versions of Chrome, Firefox, Edge and Safari.

- Interface language: English in the MVP (confirmed by the mentors). Summary and answer language: English or Montenegrin, selected by the user.

- Accessibility basics following WCAG 2.1 AA: sufficient contrast, keyboard navigation, visible focus, labels on all form fields.

- Every long operation shows its status: the processing of a book shows the stage and a percentage; a summary and an answer show that they are being written, without a percentage. Every error says what happened and what the user can do next.

- The main flow (upload → summary → question) needs no instructions.

## 4.5 Reliability and Availability

- A call to the LLM or embedding service is tried up to 3 times, 2 and then 4 seconds apart (or as long as a 429 answer asks, up to 30 seconds), on rate limits, timeouts, connection errors and server errors; other refusals (4xx) are not retried. One try is given up after 180 seconds (LLM_TIMEOUT_SECONDS).

- A job is tried up to 3 times: 5 and then 10 seconds apart, or 30 and then 60 seconds after an error of the model service, so that a limit counted per minute has freed up. An error that a new try cannot fix (a parser error, the cost limit, a request the model refuses) fails the job at once.

- The processing of a book can be continued: the chunks, every batch of embeddings and the notes of every chapter are saved as they are finished, so a new try or a retry does only what is missing and never duplicates data or cost. A summary cannot: nothing of it is stored before it is complete, so every try of its job repeats, and pays for, all its requests (known limitation, README).

- A failed job never leaves a book in “processing”: the book is marked failed with a reason and can be retried. A job that is still running 12 minutes after it started (its worker died) is marked failed by a check that runs every 5 minutes and when the worker starts. A failed summary job fails only that summary, not the book.

- The worker and API restart automatically (container restart policy). Queued jobs survive an API restart.

- No formal uptime target for the MVP; the deployed application must be available for the mentor check-ins and the final demo.

- Daily database dump: the worker runs pg_dump at 03:00 UTC into the backups folder of the storage directory and keeps the newest 7 dumps; a dump is restored by hand (docs/deploy.md). Uploaded files are kept on a persistent Railway volume and are not in the dump. The dumps are on that same volume, so they protect against a damaged database, not against the loss of the volume.

## 4.6 Maintainability

- **Code style:** Python with type hints, formatted and linted with Ruff; TypeScript in strict mode with ESLint and Prettier.

- **Structure:** the backend is divided into packages by responsibility: api (routers, with the rules of each endpoint), worker (jobs), parsing and pipeline (plain Python modules that can be tested without the web framework), llm (clients of the model services), db (ORM models) and core (settings, security, errors). There is no separate service layer. Prompts are kept in versioned files (backend/app/pipeline/prompts/); only their short variable parts, such as the sentence that names the language, are in the code.

- **Version control:** GitHub (https://github.com/DinoDj123/bookcrunchai); main is always runnable; work happens on short feature branches (feat/…, fix/…) merged by pull request after review by the other member; small, meaningful commits from both members.

- **CI:** GitHub Actions runs four jobs on every pull request and on every push to main: backend (Ruff, the two contract tests, then all pytest tests against PostgreSQL with pgvector), frontend (ESLint, Prettier, type check, build), a build of the Docker images, and the end-to-end tests in a browser on the built images with the models faked.

- **Documentation:** README (how to run locally, architecture overview, known limitations); this specification kept up to date; API documentation generated by FastAPI (OpenAPI).

- **Configuration:** models, server addresses, keys, limits (upload size, rate limits, cost per book, token budgets) and the number of parallel LLM requests are environment variables read by one settings module (backend/app/core/config.py); prices are in one file (backend/config/prices.json); the numbers of tries, the time limits and the worker’s concurrency are named constants in the code.

# 5. System Architecture

## 5.1 Architecture Overview

bookcrunch.ai is a client–server web application with a **modular monolith** on the back end and a separate **background worker**. The Next.js front end talks to one FastAPI service over a JSON REST API. Work that takes longer than a normal request (parsing, embedding, summarisation) is placed on a job queue and executed by a worker process that shares the same code base and database as the API; a question is answered inside its request. Inside the back end the code is divided into packages: api (HTTP routers), worker (jobs), parsing and pipeline (the steps of the pipeline), llm (clients of the model services) and db (ORM models).

This pattern was chosen because the team has two developers and four weeks. One deployable code base is quick to build, test and explain, while the queue and worker give the reliability that long LLM pipelines need: an upload returns immediately, progress is visible, and a failed step can be retried without repeating finished work. Microservices were rejected as unnecessary overhead for this size of system. Running the pipeline inside the web request was rejected because processing a book takes minutes and would be lost on a timeout or restart.

## 5.2 Architecture Diagram

*(Diagram in the Word version of the specification.)*

*Figure 1. High-level architecture*

*(Diagram in the Word version of the specification.)*

*Figure 2. Processing pipeline*

## 5.3 Component Description

| **Component**    | **Responsibility**                                                                                                                                             | **Technology**                                        |
|------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------|-------------------------------------------------------|
| Frontend | Pages for login, registration, library (with the upload), book (summary, contents, cost, ask) and chapter reader; polling of job status; rendering of citations and links to passages. | Next.js (App Router), React, TypeScript, Tailwind CSS |
| Backend API | Authentication, validation, ownership checks, rate limits, book and summary endpoints, question answering (inside the request: embedding, retrieval and the call to the model), queuing of jobs, OpenAPI documentation. | Python, FastAPI, Pydantic, SQLAlchemy |
| Worker | Runs the pipeline: parse → chunk → embed → chapter notes, and summary generation; retries; progress updates. Two timed tasks: failing jobs that were abandoned, and the daily database dump. | Python, ARQ |
| Parsing module   | EPUB and PDF text extraction, clean-up and chapter detection; returns a ParsedBook. No dependency on the web framework or the database.                        | zipfile, BeautifulSoup (lxml), PyMuPDF                |
| LLM client | One wrapper for all LLM calls and one for embeddings: retries, the limit on parallel requests, the cost limit per book, recording of tokens and cost. Prompts and the validation of structured output belong to the pipeline code that makes the call. Talks to any OpenAI-compatible server, so the provider is configuration. | OpenAI Python SDK; Ollama locally, a hosted provider of open-weight models on the demo host |
| Retrieval module | Embedding of chunks and questions, vector search, citation verification.                                                                                       | BAAI bge-m3 (open source) through an OpenAI-compatible embeddings endpoint, pgvector |
| Database | Users, books, chapters, chunks with embeddings, summaries with chapter summaries and key ideas, questions, citations, jobs and usage. | PostgreSQL with pgvector |
| Job queue | Holds queued jobs between the API and the worker; also the counters of the rate limits. | Redis |
| File storage | Uploaded book files, under generated names in one directory that only the API and the worker read (there is no endpoint that returns a file); the daily database dumps. | Docker volume locally, Railway volume on the demo host |
| Reverse proxy    | Routes page requests to the frontend and /api requests to the backend, so both share one origin. Locally it also serves HTTP; on Railway, Railway terminates HTTPS in front of it. | Caddy                                                 |

## 5.4 Communication and Integration

- **Browser ↔ backend:** REST over HTTPS, JSON bodies, base path /api/v1. File upload uses multipart/form-data. The session JWT travels in an httpOnly cookie; because the proxy serves the frontend and the API from the same origin, no cross-site cookie configuration is needed.

- **Status updates:** the frontend asks every 2.5 seconds while a job is running: the job endpoint on the book page, the list of books in the library. WebSockets and server-sent events were considered and rejected for the MVP because polling is simpler and sufficient.

- **API ↔ worker:** the API writes a job row to PostgreSQL and enqueues the job ID in Redis; the worker reads its input from the database and writes results and progress back to it. PostgreSQL is the single source of truth for job status.

- **LLM:** the OpenAI Chat Completions API, spoken by Ollama, vLLM and the hosting providers of open-weight models, through the OpenAI Python SDK with a configurable base URL. Structured results (summary, answer with citations) are requested as JSON in the prompt and validated with Pydantic before they are stored.

- **Embeddings:** the OpenAI-compatible embeddings endpoint of the server that runs bge-m3; batched requests for chunks, a single request for a question.

- **Parser and pipeline contracts:** parse_book(file_path) → ParsedBook (docs/contracts/parse_book.md), and the functions for chunking, chapter notes, embeddings, retrieval and answers (docs/contracts/pipeline.md). The worker and the API get these functions only through the contracts and check what they return before they store it, which lets parsing, pipeline and platform work proceed in parallel. The book summary step is not in a contract; the worker calls it directly.

## 5.5 Deployment Architecture

Locally, all services run as Docker containers defined in one Docker Compose file: proxy, frontend, api, worker, postgres (with pgvector) and redis. The demo runs on Railway (https://railway.com), as proposed by the mentors; Coinis would provide further infrastructure if development continues after the programme. The proxy, the frontend and the backend are built from the same Dockerfiles in both places; on Railway the API and the worker start together in one container. The database and Redis come from Railway’s templates there (PostgreSQL 18 with pgvector, Redis 8) and from pinned images locally (PostgreSQL 17 with pgvector 0.8.7, Redis 7).

- **Environments:** local development on each developer’s machine, and one production (demo) environment on Railway. A separate staging environment is not planned.

- **Railway services (deployed since 01.12.2026, https://proxy-production-43ff3358.up.railway.app; set-up and variables in docs/deploy.md):** proxy (Caddy, the only service with a public domain), frontend, backend, PostgreSQL with pgvector (Railway template) and Redis, connected over Railway’s private network. Keeping Caddy keeps one origin for the frontend and the API, so the session cookie needs no cross-site configuration (7.3). The API and the worker run in **one** backend service, because a Railway volume can be attached to only one service, and the worker must read the files the API stores. Alternatives are listed in Appendix D.

- **Where the models run:** Railway offers no GPUs, and running an LLM on its CPUs would take far longer than the targets in 4.1. The demo therefore uses a hosted provider of open-weight models through its OpenAI-compatible API: OpenRouter (chosen on 30.11.2026; whether a budget is available is still open, Appendix E); during development each developer can use Ollama locally. Free tiers have low limits (for example 8,000 tokens per minute and 200,000 tokens per day for the large models on Groq in November 2026), so the demo books are processed in advance and served from the cache (FR-014). The bge-m3 embedding model is served by OpenRouter as well (baai/bge-m3, 0.01 USD per million tokens on 02.12.2026, about 0.002 USD for the largest test book), with the same key as the LLM and with one fixed provider, so the chunks of a book and the questions about it get their vectors from the same server (Appendix D). Locally it runs in Ollama.

- **CI/CD:** GitHub Actions runs linting, tests, a build of the images and end-to-end tests on every pull request (Section 4.6). Railway builds the services from the GitHub repository and deploys main on every push.

- **Database migrations:** Alembic. On Railway “alembic upgrade head” is the pre-deploy command of the backend service: it runs before a new version starts, and a failed migration leaves the previous version running. Locally it is run by hand (README).

- **Early deployment:** the application was first deployed on 01.12.2026, two weeks before the presentation, so that deployment problems are found long before the demo.

# 6. Data Model

## 6.1 Entity-Relationship Diagram

*(Diagram in the Word version of the specification.)*

*Figure 3. Entity-relationship diagram (crow’s foot marks the “many” side)*

## 6.2 Entity Descriptions

All primary keys are UUIDs generated by the application. All tables have a created_at timestamp with a default of the current time; it is listed only once below. Columns are NOT NULL unless marked NULL. Rows that link two things of one book (chunks, chapter summaries, key ideas, citations) store book_id and reference those things with composite foreign keys, for example (chapter_id, book_id) → chapters (id, book_id), so the database refuses a link to another book; chapters, chunks, summaries and questions therefore have UNIQUE (id, book_id). All these foreign keys cascade on delete, so that deleting a book removes everything derived from it (Section 6.3). The other foreign keys that queries follow (book_id on chunks, jobs, questions and llm_usage; user_id on questions; summary_id and chapter_id on chapter summaries and key ideas; question_id and chunk_id on citations; job_id on llm_usage) have an ordinary index; owner_id on books and book_id on chapters and summaries are covered by the unique indexes that start with them. The implementation is backend/app/db/models.py; the schema is created by Alembic migrations.

### users

A registered user.

| **Attribute** | **Type**     | **Constraints**  | **Description**                   |
|---------------|--------------|------------------|-----------------------------------|
| id            | UUID         | PK               | Unique identifier                 |
| email         | VARCHAR(255) | UNIQUE, NOT NULL, CHECK lower case | Login email, stored in lower case |
| password_hash | VARCHAR(255) | NOT NULL         | Argon2id hash of the password     |
| created_at    | TIMESTAMPTZ  | DEFAULT NOW()    | Record creation time              |

### books

An uploaded book or a demo book.

| **Attribute**     | **Type**     | **Constraints**                | **Description**                            |
|-------------------|--------------|--------------------------------|--------------------------------------------|
| id                | UUID         | PK                             | Unique identifier                          |
| owner_id          | UUID         | FK → users.id, NOT NULL        | Uploading user (seed user for demo books)  |
| title             | VARCHAR(500) | NOT NULL                       | From metadata, or the uploaded file name if missing |
| author            | VARCHAR(300) | NULL                           | From metadata                              |
| source_language | VARCHAR(8) | NULL | Language of the book as its file gives it (the EPUB package metadata or the PDF catalog), cut to the language code (“en-US” becomes “en”); NULL when the file gives none. The language is not detected from the text |
| file_format       | VARCHAR(4)   | NOT NULL, epub \| pdf          | Format of the uploaded file                |
| file_sha256       | CHAR(64)     | NOT NULL, UNIQUE with owner_id | Hash of the file, used for de-duplication  |
| file_path         | VARCHAR(500) | NOT NULL                       | Generated name of the stored file, relative to the storage directory |
| file_size_bytes   | BIGINT       | NOT NULL, \> 0                 | File size                                  |
| status            | VARCHAR(12)  | NOT NULL                       | uploaded \| processing \| ready \| failed  |
| error_code        | VARCHAR(40)  | NULL                           | Reason when status is failed               |
| chapters_detected | BOOLEAN      | NOT NULL, DEFAULT TRUE         | False when the book was split into parts   |
| word_count        | INTEGER      | NULL                           | Total words after clean-up                 |
| is_demo           | BOOLEAN      | NOT NULL, DEFAULT FALSE        | True for shared public-domain books        |

### chapters

A chapter (or part) of a book, in reading order.

| **Attribute** | **Type**     | **Constraints**                  | **Description**                        |
|---------------|--------------|----------------------------------|----------------------------------------|
| id            | UUID         | PK                               | Unique identifier                      |
| book_id       | UUID         | FK → books.id, ON DELETE CASCADE | Owning book                            |
| position      | INTEGER      | NOT NULL, UNIQUE with book_id    | Order in the book, starting at 1       |
| title         | VARCHAR(500) | NOT NULL                         | Chapter title                          |
| kind | VARCHAR(12) | NOT NULL, CHECK | chapter \| front_matter \| back_matter |
| word_count    | INTEGER      | NOT NULL                         | Words in the chapter                   |
| notes | TEXT | NULL | Chapter notes from the map step. Written for chapters and front matter; back matter gets none and stays NULL |

### chunks

A passage of whole paragraphs from one chapter; the unit of retrieval and citation. Only a single paragraph longer than 500 words is cut, on sentence boundaries (FR-006).

| **Attribute** | **Type**     | **Constraints**                     | **Description**                         |
|---------------|--------------|-------------------------------------|-----------------------------------------|
| id            | UUID         | PK                                  | Unique identifier                       |
| book_id       | UUID         | FK → books.id, ON DELETE CASCADE    | Owning book (stored for fast filtering) |
| chapter_id    | UUID         | FK (chapter_id, book_id) → chapters (id, book_id), ON DELETE CASCADE | Owning chapter of the same book |
| position      | INTEGER      | NOT NULL, UNIQUE with chapter_id    | Order inside the chapter                |
| text          | TEXT         | NOT NULL                            | Passage text                            |
| token_count | INTEGER | NOT NULL | Size of the passage in tokens, estimated as four characters per token |
| page_start    | INTEGER      | NULL                                | First page (PDF only)                   |
| embedding | VECTOR(1024) | NULL, HNSW index (cosine: vector_cosine_ops, pgvector’s default parameters) | Embedding of the text |

### summaries

One summary of a book for a given length and language (the cache key).

| **Attribute**               | **Type**    | **Constraints**                  | **Description**                        |
|-----------------------------|-------------|----------------------------------|----------------------------------------|
| id                          | UUID        | PK                               | Unique identifier                      |
| book_id                     | UUID        | FK → books.id, ON DELETE CASCADE | Summarised book                        |
| length                      | VARCHAR(8)  | NOT NULL, 5min \| 15min          | Reading length                         |
| language                    | VARCHAR(8)  | NOT NULL, en \| cnr              | Output language                        |
| status                      | VARCHAR(12) | NOT NULL                         | queued \| running \| ready \| failed   |
| overview                    | TEXT        | NULL                             | One-paragraph overview                 |
| word_count                  | INTEGER     | NULL                             | Total words of the summary             |
| model                       | VARCHAR(60) | NULL                             | Model that produced it                 |
| (book_id, length, language) | –           | UNIQUE                           | Guarantees one summary per combination |

### chapter_summaries

The summary of one chapter inside a book summary.

| **Attribute** | **Type** | **Constraints**                      | **Description**                        |
|---------------|----------|--------------------------------------|----------------------------------------|
| id            | UUID     | PK                                   | Unique identifier                      |
| book_id | UUID | NOT NULL | Book of the summary and the chapter |
| summary_id | UUID | FK (summary_id, book_id) → summaries (id, book_id), ON DELETE CASCADE | Parent summary |
| chapter_id | UUID | FK (chapter_id, book_id) → chapters (id, book_id), ON DELETE CASCADE | Summarised chapter |
| content       | TEXT     | NOT NULL                             | Chapter summary in the output language |

### key_ideas

A key idea of the book, linked to the chapter it comes from.

| **Attribute** | **Type** | **Constraints**                      | **Description**   |
|---------------|----------|--------------------------------------|-------------------|
| id            | UUID     | PK                                   | Unique identifier |
| book_id | UUID | NOT NULL | Book of the summary and the chapter |
| summary_id | UUID | FK (summary_id, book_id) → summaries (id, book_id), ON DELETE CASCADE | Parent summary |
| chapter_id | UUID | FK (chapter_id, book_id) → chapters (id, book_id), ON DELETE CASCADE | Source chapter |
| position      | INTEGER  | NOT NULL                             | Order in the list |
| text          | TEXT     | NOT NULL                             | The idea          |

### questions

A question asked about a book, with its answer.

| **Attribute** | **Type**     | **Constraints**                  | **Description**                                  |
|---------------|--------------|----------------------------------|--------------------------------------------------|
| id            | UUID         | PK                               | Unique identifier                                |
| book_id       | UUID         | FK → books.id, ON DELETE CASCADE | Book the question is about                       |
| user_id       | UUID         | FK → users.id                    | User who asked                                   |
| question      | VARCHAR(500) | NOT NULL                         | Question text                                    |
| answer        | TEXT         | NOT NULL                         | Answer text with citation markers                |
| language      | VARCHAR(8)   | NOT NULL, en \| cnr              | Answer language                                  |
| answerable    | BOOLEAN      | NOT NULL                         | False when the book does not answer the question |

### citations

A verified link from an answer to a chunk.

| **Attribute** | **Type** | **Constraints**                      | **Description**                     |
|---------------|----------|--------------------------------------|-------------------------------------|
| id            | UUID     | PK                                   | Unique identifier                   |
| book_id | UUID | NOT NULL | Book the question is about |
| question_id | UUID | FK (question_id, book_id) → questions (id, book_id), ON DELETE CASCADE | Answer that cites |
| chunk_id | UUID | FK (chunk_id, book_id) → chunks (id, book_id), ON DELETE CASCADE | Cited passage |
| position      | INTEGER  | NOT NULL                             | Citation number shown in the answer |
| quote | TEXT | NOT NULL | Verbatim quote found in the chunk: the text of the chunk itself, with runs of whitespace collapsed, not the model’s copy of it |

### jobs

A background job.

| **Attribute**             | **Type**      | **Constraints**                  | **Description**                                             |
|---------------------------|---------------|----------------------------------|-------------------------------------------------------------|
| id                        | UUID          | PK                               | Unique identifier                                           |
| book_id                   | UUID          | FK → books.id, ON DELETE CASCADE | Book being processed                                        |
| type                      | VARCHAR(24)   | NOT NULL                         | process_book \| generate_summary                            |
| status                    | VARCHAR(12)   | NOT NULL                         | queued \| running \| done \| failed                         |
| stage | VARCHAR(24) | NULL, CHECK | parsing \| chunking \| embedding \| chapter_notes \| reduce |
| progress | SMALLINT | NOT NULL, DEFAULT 0, 0–100 | Progress percentage |
| params | JSONB | NULL | For a generate_summary job: summary_id, length and language; summary_id is how a job is linked to its summary. NULL for a process_book job |
| error_code, error_message | VARCHAR(40), TEXT | NULL | Failure reason |
| attempts | SMALLINT | NOT NULL, DEFAULT 0, ≥ 0 | Number of attempts |
| started_at, finished_at   | TIMESTAMPTZ   | NULL                             | Timing                                                      |

### llm_usage

One record per model call (LLM or embeddings) that got an answer; the basis for token and cost reporting. The tries of one call (up to 3, Section 4.5) share one record, a call that fails every try leaves none, and a batch of embeddings is one record with 0 output tokens.

| **Attribute** | **Type**      | **Constraints**                  | **Description**                         |
|---------------|---------------|----------------------------------|-----------------------------------------|
| id            | UUID          | PK                               | Unique identifier                       |
| book_id       | UUID          | FK → books.id, ON DELETE CASCADE | Book the call belongs to                |
| job_id        | UUID          | FK → jobs.id, NULL, ON DELETE SET NULL | Job, if the call was made by the worker |
| step | VARCHAR(16) | NOT NULL, CHECK | map \| reduce \| embed \| qa |
| model         | VARCHAR(60)   | NOT NULL                         | Model identifier                        |
| input_tokens  | INTEGER       | NOT NULL, ≥ 0                    | Tokens sent                             |
| output_tokens | INTEGER       | NOT NULL, ≥ 0                    | Tokens received                         |
| cost_usd      | NUMERIC(10,6) | NOT NULL, ≥ 0                    | Estimated cost from the price table     |

## 6.3 Data Validation Rules

- Email: valid format, unique, stored in lower case (also a database CHECK constraint), in a column of 255 characters. Password: 8–128 characters at registration; at login only the upper limit is checked.

- Upload: extension .epub or .pdf, matching file signature, size at most 50 MB (MAX_UPLOAD_BYTES). An empty file has no signature and is refused as an unsupported file; the database also has CHECK file_size_bytes > 0.

- A user cannot have two books with the same file hash (unique owner_id + file_sha256).

- Book status and file format, chapter kind, summary status, job status, job type and job stage, the usage step, and the length and language of summaries and the language of questions accept only the listed values (enforced in the application and by database CHECK constraints).

- Chapter position is unique within a book; chunk position is unique within a chapter.

- A chunk always belongs to exactly one chapter of the same book.

- Only one summary exists per book, length and language.

- A chapter summary and a key idea must reference a summary and a chapter of the same book, and a citation must reference a chunk of the book the question is about (enforced by composite foreign keys).

- A citation is stored only if its quote is found in a passage that was given to the model: in the referenced chunk or, with a warning, in another passage of the same request, and the citation then points to that chunk. The comparison ignores case, runs of whitespace and the typographic form of quotation marks, apostrophes, dashes and ellipses (FR-011); what is stored is the text of the chunk.

- Question text: 1–500 characters after trimming.

- Token counts and cost in llm_usage are never negative, and neither is the number of attempts of a job (CHECK constraints); progress is between 0 and 100.

- Deleting a book deletes all derived rows (cascade), its usage records included, and the stored file. A demo book cannot be deleted through the API (409 DEMO_BOOK), and a book is not deleted while one of its jobs is running (409 BOOK_BUSY).

# 7. API Specification

## 7.1 API Design Principles

- REST over HTTPS with JSON (the upload is multipart/form-data); resource names are plural nouns in lower case.

- All endpoints are versioned under /api/v1.

- Long operations (processing a book, generating a summary) return 202 Accepted with a job that the client polls; cached results return 200 immediately. A question is answered inside the request (200): it takes seconds, not minutes.

- Standard status codes: 200, 201, 202, 204, 400, 401, 404, 405, 409, 413, 415, 422, 429, 500, 502, 503. 502 means the language or embedding model could not answer (questions, FR-011). On every endpoint, an unknown path gives 404 NOT_FOUND, a wrong method 405 METHOD_NOT_ALLOWED, an id that is not a UUID 422 VALIDATION_ERROR and an unexpected error 500 INTERNAL_ERROR.

- One error format for all endpoints: { "error": { "code": "BOOK_NOT_FOUND", "message": "…", "details": { } } }. Codes are stable strings the frontend can rely on. details is always present: for VALIDATION_ERROR it holds errors, a list of { loc, msg }; for RATE_LIMITED it holds retry_after_seconds; otherwise it is empty. The one answer in another format comes from the proxy, which refuses a request body over 51 MB before the API sees it.

- A request over a rate limit (Section 4.2) gets 429 RATE_LIMITED with details.retry_after_seconds and the same number of seconds in a Retry-After header. The limits are counted in Redis in fixed windows and their numbers are settings; if Redis cannot be reached, a limit is not applied (the request passes) so that a Redis outage does not stop logins.

- Identifiers are UUIDs; timestamps are ISO 8601 in UTC.

- The OpenAPI specification is generated by FastAPI and available at /api/v1/docs; it is the detailed reference for request and response schemas.

## 7.2 Endpoint Documentation

Overview of all endpoints:

| **Method and path**                        | **Purpose**                                                | **Auth** |
|--------------------------------------------|------------------------------------------------------------|----------|
| POST /api/v1/auth/register                 | Create an account and start a session                      | No       |
| POST /api/v1/auth/login                    | Log in                                                     | No       |
| POST /api/v1/auth/logout                   | End the session                                            | Yes      |
| GET /api/v1/auth/me                        | Current user                                               | Yes      |
| POST /api/v1/books                         | Upload a book and queue processing                         | Yes      |
| GET /api/v1/books                          | List own books and demo books                              | Yes      |
| GET /api/v1/books/{id}                     | Book details, status and cost totals                       | Yes      |
| DELETE /api/v1/books/{id}                  | Delete an own book and all derived data                    | Yes      |
| POST /api/v1/books/{id}/retry              | Retry failed processing                                    | Yes      |
| GET /api/v1/books/{id}/chapters            | Table of contents                                          | Yes      |
| GET /api/v1/books/{id}/chapters/{position} | Chapter text as a list of chunks (reader, citation target) | Yes      |
| POST /api/v1/books/{id}/summaries          | Get or generate a summary for a length and language        | Yes      |
| GET /api/v1/books/{id}/summaries           | Read a summary (query: length, language)                   | Yes      |
| POST /api/v1/books/{id}/questions          | Ask a question; returns the answer with citations          | Yes      |
| GET /api/v1/books/{id}/questions           | Question history of the book                               | Yes      |
| GET /api/v1/books/{id}/usage               | Tokens and estimated cost by step                          | Yes      |
| GET /api/v1/jobs/{id}                      | Job status, stage and progress                             | Yes      |
| GET /api/v1/health                         | Health check                                               | No       |

The endpoints without a table below: POST /auth/register and POST /auth/logout are described in Section 7.3; GET /auth/me returns 200 with { id, email }; GET /health returns 200 with { status: "ok" } and does not touch the database. GET /books has no paging.

Details of the main endpoints:

| **Field**            | **Value**                                                       |
|----------------------|-----------------------------------------------------------------|
| **Endpoint**         | POST /api/v1/auth/login                                         |
| **Description**      | Log in with email and password.                                 |
| **Auth Required**    | No                                                              |
| **Path Parameters**  | None                                                            |
| **Query Parameters** | None                                                            |
| **Request Body**     | { email: string, password: string }                             |
| **Success Response** | 200 OK – { id, email }; sets the session cookie                 |
| **Error Responses**  | 401 INVALID_CREDENTIALS, 422 VALIDATION_ERROR, 429 RATE_LIMITED |

<table>
<colgroup>
<col style="width: 22%" />
<col style="width: 77%" />
</colgroup>
<thead>
<tr class="header">
<th><strong>Field</strong></th>
<th><strong>Value</strong></th>
</tr>
</thead>
<tbody>
<tr class="odd">
<td><strong>Endpoint</strong></td>
<td>POST /api/v1/books</td>
</tr>
<tr class="even">
<td><strong>Description</strong></td>
<td>Upload a book file and queue processing.</td>
</tr>
<tr class="odd">
<td><strong>Auth Required</strong></td>
<td>Yes – session cookie</td>
</tr>
<tr class="even">
<td><strong>Path Parameters</strong></td>
<td>None</td>
</tr>
<tr class="odd">
<td><strong>Query Parameters</strong></td>
<td>None</td>
</tr>
<tr class="even">
<td><strong>Request Body</strong></td>
<td>multipart/form-data with one field: file (.epub or .pdf, at most 50 MB)</td>
</tr>
<tr class="odd">
<td><strong>Success Response</strong></td>
<td><p>202 Accepted – { book: { id, title, status }, job: { id, status } }</p>
<p>200 OK with the existing book, in the same format, if this user already uploaded the same file; job is its processing job in whatever status, or null if it has none</p></td>
</tr>
<tr class="even">
<td><strong>Error Responses</strong></td>
<td>401 UNAUTHENTICATED, 413 FILE_TOO_LARGE, 415 UNSUPPORTED_FILE_TYPE, 422 VALIDATION_ERROR, 429 RATE_LIMITED (20 processed books per hour per user; only an upload that is stored and a retry are counted, not a rejected file or a file the user already uploaded), 503 QUEUE_UNAVAILABLE (the job queue cannot be reached; a new book and its file are not kept, and the upload can be repeated). The rate limit is checked before the file is read, so a user who is over it gets 429 for any upload. 413 is answered from the declared size of the request, before the body is read; 415 also covers a file whose first bytes are not those of an EPUB or a PDF, whatever its extension.</td>
</tr>
</tbody>
</table>

| **Field** | **Value** |
|--|--|
| **Endpoint** | GET /api/v1/books |
| **Description** | The library: the user’s own books and the demo books, newest first. |
| **Auth Required** | Yes – session cookie |
| **Path Parameters** | None |
| **Query Parameters** | None |
| **Request Body** | N/A |
| **Success Response** | 200 OK – { books: [ { id, title, author, file_format, status, error_code, word_count, is_demo, created_at } ] } |
| **Error Responses** | 401 UNAUTHENTICATED |

| **Field**            | **Value**                                                                                                                                                                                             |
|----------------------|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Endpoint**         | GET /api/v1/books/{id}                                                                                                                                                                                |
| **Description**      | Retrieve one book with processing status and cost totals.                                                                                                                                             |
| **Auth Required**    | Yes – session cookie                                                                                                                                                                                  |
| **Path Parameters**  | id: UUID – book ID                                                                                                                                                                                    |
| **Query Parameters** | None                                                                                                                                                                                                  |
| **Request Body**     | N/A                                                                                                                                                                                                   |
| **Success Response** | 200 OK – { id, title, author, source_language, file_format, status, error_code, error_message, chapters_detected, chapter_count, word_count, is_demo, active_job, usage: { input_tokens, output_tokens, cost_usd } }. active_job is { id, type, status, stage, progress } for a queued or running processing job (process_book), otherwise null; a summary that is being generated has its own job in GET /books/{id}/summaries and does not appear here. error_message is the message of the failed job, null unless the status is failed. cost_usd is a decimal string ("0.032000") here and in /usage. |
| **Error Responses**  | 401 UNAUTHENTICATED, 404 BOOK_NOT_FOUND (also for books of other users), 422 VALIDATION_ERROR (id is not a UUID) |

| **Field** | **Value** |
|--|--|
| **Endpoint** | GET /api/v1/books/{id}/chapters |
| **Description** | Table of contents in reading order. Empty until the book has been parsed. |
| **Auth Required** | Yes – session cookie |
| **Path Parameters** | id: UUID – book ID |
| **Query Parameters** | None |
| **Request Body** | N/A |
| **Success Response** | 200 OK – { chapters: [ { position, title, kind, word_count, has_notes } ] }. kind is chapter, front_matter or back_matter; has_notes tells whether the chapter notes exist. |
| **Error Responses** | 401 UNAUTHENTICATED, 404 BOOK_NOT_FOUND (also for books of other users), 422 VALIDATION_ERROR (id is not a UUID) |

| **Field** | **Value** |
|--|--|
| **Endpoint** | GET /api/v1/books/{id}/chapters/{position} |
| **Description** | The text of one chapter for the chapter reader, as its chunks in reading order. It is the target of a citation (chunk_id, FR-011) and of a key idea (chapter_position, FR-009). Works in any status of the book once the chapter exists, because chapters and their chunks are stored together. |
| **Auth Required** | Yes – session cookie |
| **Path Parameters** | id: UUID – book ID; position: integer – the chapter’s position, as in GET /chapters |
| **Query Parameters** | None |
| **Request Body** | N/A |
| **Success Response** | 200 OK – { position, title, kind, word_count, previous, next, chunks: [ { id, position, text, page_start } ] }. previous and next are { position, title } of the neighbouring chapters, null at either end of the book. text is whole paragraphs joined with a blank line ("\n\n", pipeline contract section 2), so the reader shows them as paragraphs; page_start is null for EPUB. |
| **Error Responses** | 401 UNAUTHENTICATED, 404 BOOK_NOT_FOUND (also for books of other users; demo books can be read), 404 CHAPTER_NOT_FOUND (no chapter at this position), 422 VALIDATION_ERROR (id is not a UUID or position is not an integer) |

| **Field** | **Value** |
|--|--|
| **Endpoint** | GET /api/v1/books/{id}/usage |
| **Description** | Tokens and estimated cost of the book by pipeline step and in total (FR-013). |
| **Auth Required** | Yes – session cookie |
| **Path Parameters** | id: UUID – book ID |
| **Query Parameters** | None |
| **Request Body** | N/A |
| **Success Response** | 200 OK – { steps: [ { step, input_tokens, output_tokens, cost_usd } ], total: { input_tokens, output_tokens, cost_usd } }. step is map, reduce, embed or qa; only steps with at least one call are listed. |
| **Error Responses** | 401 UNAUTHENTICATED, 404 BOOK_NOT_FOUND (also for books of other users), 422 VALIDATION_ERROR (id is not a UUID) |

| **Field** | **Value** |
|--|--|
| **Endpoint** | DELETE /api/v1/books/{id} |
| **Description** | Delete an own book with everything derived from it (chapters, passages, summaries, questions, jobs and usage records) and its stored file (FR-015). |
| **Auth Required** | Yes – session cookie |
| **Path Parameters** | id: UUID – book ID |
| **Query Parameters** | None |
| **Request Body** | None |
| **Success Response** | 204 No Content |
| **Error Responses** | 401 UNAUTHENTICATED, 404 BOOK_NOT_FOUND (also for books of other users), 409 DEMO_BOOK (a demo book is deleted by no one), 409 BOOK_BUSY (a job of the book, processing or a summary, is running; the book can be deleted once it has finished; a job that only waits in the queue is deleted with the book), 422 VALIDATION_ERROR (id is not a UUID) |

| **Field**            | **Value**                                                                                                                                                                                                                                                                                                     |
|----------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Endpoint**         | POST /api/v1/books/{id}/retry                                                                                                                                                                                                                                                                                 |
| **Description**      | Process a failed book again. The failed job is queued again under the same ID. A book whose job is still queued is only handed to the queue again.                                                                                                                                                            |
| **Auth Required**    | Yes – session cookie                                                                                                                                                                                                                                                                                          |
| **Path Parameters**  | id: UUID – book ID                                                                                                                                                                                                                                                                                            |
| **Query Parameters** | None                                                                                                                                                                                                                                                                                                          |
| **Request Body**     | None                                                                                                                                                                                                                                                                                                          |
| **Success Response** | 202 Accepted – { book: { id, title, status }, job: { id, status } }                                                                                                                                                                                                                                           |
| **Error Responses**  | 401 UNAUTHENTICATED, 404 BOOK_NOT_FOUND (also for books of other users), 409 BOOK_NOT_FAILED (the book is being processed or is ready), 422 VALIDATION_ERROR (id is not a UUID), 429 RATE_LIMITED (a retry counts towards the upload limit), 503 QUEUE_UNAVAILABLE (the job cannot be queued now, because the queue cannot be reached or still holds the earlier delivery of this job; the book keeps the status it had and the retry can be repeated) |

<table>
<colgroup>
<col style="width: 22%" />
<col style="width: 77%" />
</colgroup>
<thead>
<tr class="header">
<th><strong>Field</strong></th>
<th><strong>Value</strong></th>
</tr>
</thead>
<tbody>
<tr class="odd">
<td><strong>Endpoint</strong></td>
<td>POST /api/v1/books/{id}/summaries</td>
</tr>
<tr class="even">
<td><strong>Description</strong></td>
<td>Return the summary for the given length and language, or queue its generation.</td>
</tr>
<tr class="odd">
<td><strong>Auth Required</strong></td>
<td>Yes – session cookie</td>
</tr>
<tr class="even">
<td><strong>Path Parameters</strong></td>
<td>id: UUID – book ID</td>
</tr>
<tr class="odd">
<td><strong>Query Parameters</strong></td>
<td>None</td>
</tr>
<tr class="even">
<td><strong>Request Body</strong></td>
<td>{ length: "5min" | "15min", language: "en" | "cnr" }</td>
</tr>
<tr class="odd">
<td><strong>Success Response</strong></td>
<td><p>200 OK – { id, status: "ready", length, language, overview, chapters: [ { chapter_position, title, content } ], key_ideas: [ { text, chapter_position } ], word_count, job: null } when cached</p>
<p>202 Accepted – { summary: { id, status }, job: { id, status } } when generation was queued or is already running; a failed summary is queued again with a new job</p></td>
</tr>
<tr class="even">
<td><strong>Error Responses</strong></td>
<td>401 UNAUTHENTICATED, 404 BOOK_NOT_FOUND, 409 BOOK_NOT_READY, 422 VALIDATION_ERROR, 429 RATE_LIMITED (20 summary jobs started per hour per user; a ready summary is never refused), 503 QUEUE_UNAVAILABLE (the summary and its job stay queued; the same request later hands the job to the queue)</td>
</tr>
</tbody>
</table>

| **Field**            | **Value**                                                                                                                                                                                                 |
|----------------------|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Endpoint**         | GET /api/v1/books/{id}/summaries                                                                                                                                                                          |
| **Description**      | Read the summary for a length and language in any state (queued, running, ready, failed).                                                                                                                |
| **Auth Required**    | Yes – session cookie                                                                                                                                                                                      |
| **Path Parameters**  | id: UUID – book ID                                                                                                                                                                                        |
| **Query Parameters** | length: "5min" \| "15min"; language: "en" \| "cnr" (both required)                                                                                                                                         |
| **Request Body**     | N/A                                                                                                                                                                                                       |
| **Success Response** | 200 OK – the body of POST’s 200 answer. Until the summary is ready, overview and word_count are null, chapters and key_ideas are empty, and job is its latest job { id, status, stage, progress, error_code, error_message } |
| **Error Responses**  | 401 UNAUTHENTICATED, 404 BOOK_NOT_FOUND, 404 SUMMARY_NOT_FOUND, 422 VALIDATION_ERROR                                                                                                                       |

| **Field** | **Value** |
|---|---|
| **Endpoint** | POST /api/v1/books/{id}/questions |
| **Description** | Ask a question about the book and receive a grounded answer (FR-011; pipeline contract 1.1, section 13). The question is embedded, the 8 nearest passages of the book are retrieved and the model answers only from them. |
| **Auth Required** | Yes – session cookie |
| **Path Parameters** | id: UUID – book ID |
| **Query Parameters** | None |
| **Request Body** | { question: string (1–500 characters after trimming), language: "en" \| "cnr" } – language is the language of the answer |
| **Success Response** | 200 OK – { id, question, answer, answerable, citations: \[ { position, chunk_id, chapter_position, chapter_title, quote, page_start } \] }. question is the trimmed text; answer contains the markers [1], [2] … of the citations, which are ordered by position; chapter_position opens the chapter reader and chunk_id the passage in it; page_start is null for EPUB. When the book does not answer the question: answerable false, no citations, and answer says so in the selected language. The question, the answer and the citations are stored (GET below). |
| **Error Responses** | 401 UNAUTHENTICATED, 404 BOOK_NOT_FOUND (also for books of other users, and when the book is deleted while the answer is being written; demo books can be asked about), 409 BOOK_NOT_READY (the book is not processed yet, or a passage of it has no embedding yet: such a passage could not be found, and the answer could wrongly be that the book does not answer the question), 422 VALIDATION_ERROR, 429 RATE_LIMITED (30 questions per hour per user, QUESTION_RATE_LIMIT; every accepted question counts, also one that fails afterwards, as it may already have cost something), 502 LLM_UNAVAILABLE (the embedding or language model cannot be reached now, or gave invalid answers twice; the user may ask again), 502 LLM_REQUEST_FAILED (the model refuses the request, for example a wrong key or model name, or a model that has no price in the price table; asking again will not help), 500 INTERNAL_ERROR (an answer that breaks the pipeline contract). Nothing is stored when the question fails; the cost of the calls already made stays in llm_usage (step qa). |

| **Field** | **Value** |
|---|---|
| **Endpoint** | GET /api/v1/books/{id}/questions |
| **Description** | Question history of the book: the questions the current user asked about it, with their answers and citations (use case “Ask a question about a book”, postcondition). |
| **Auth Required** | Yes – session cookie |
| **Path Parameters** | id: UUID – book ID |
| **Query Parameters** | None |
| **Request Body** | N/A |
| **Success Response** | 200 OK – { questions: \[ { id, question, answer, answerable, language, created_at, citations: \[ { position, chunk_id, chapter_position, chapter_title, quote, page_start } \] } \] }. Every item is the body of POST’s answer plus language (of the answer) and created_at. The latest 100 questions, oldest first, as a conversation is read. Only the user’s own questions, also on a demo book, which many users read. An empty list before the first question, in any status of the book. |
| **Error Responses** | 401 UNAUTHENTICATED, 404 BOOK_NOT_FOUND (also for books of other users), 422 VALIDATION_ERROR (id is not a UUID) |

| **Field**            | **Value**                                                                                                   |
|----------------------|-------------------------------------------------------------------------------------------------------------|
| **Endpoint**         | GET /api/v1/jobs/{id}                                                                                       |
| **Description**      | Read the status of a background job.                                                                        |
| **Auth Required**    | Yes – session cookie                                                                                        |
| **Path Parameters**  | id: UUID – job ID                                                                                           |
| **Query Parameters** | None                                                                                                        |
| **Request Body**     | N/A                                                                                                         |
| **Success Response** | 200 OK – { id, book_id, type, status, stage, progress, error_code, error_message, started_at, finished_at } |
| **Error Responses** | 401 UNAUTHENTICATED, 404 JOB_NOT_FOUND (also for jobs of other users’ books; jobs of demo books can be read), 422 VALIDATION_ERROR (id is not a UUID) |

## 7.3 Authentication and Authorization

**Status: confirmed by the mentors (Appendix E).**

1.  Registration: POST /auth/register validates the input (email, password of 8 to 128 characters; the email is trimmed and put in lower case, the password is taken exactly as typed), stores the user with an Argon2id password hash and logs the user in: 201 Created with { id, email } and the session cookie; 409 EMAIL_TAKEN if the email is already registered, 422 VALIDATION_ERROR for invalid input, 429 RATE_LIMITED.

2.  Login: POST /auth/login verifies the password and issues a JWT signed with HS256 that contains the user ID (sub), the time of issue (iat) and an expiry time (exp) 24 hours ahead. An unknown email and a wrong password get the same answer, 401 INVALID_CREDENTIALS.

3.  The token is returned in an httpOnly, Secure, SameSite=Lax cookie named session, so page scripts cannot read it. Only in local development, which runs on plain HTTP, the cookie is set without Secure. The cookie lives as long as the token (Max-Age of 24 hours). Outside local development (ENVIRONMENT other than local, or a SITE_ADDRESS whose host is not localhost or 127.0.0.1) the API does not start with the default JWT secret or one shorter than 32 characters.

4.  Every protected endpoint uses one FastAPI dependency that reads the cookie, verifies signature and expiry, and loads the user. A missing or invalid token, or a token of a user that no longer exists, gives 401 UNAUTHENTICATED.

5.  Logout: POST /auth/logout clears the cookie and answers 204 No Content; it needs a session like every protected endpoint. There is no list of issued tokens on the server, so a token that was copied before logout stays valid until it expires. This is a known limitation.

6.  There is no refresh token in the MVP; after 24 hours the user logs in again. This is a known limitation.

Authorisation is ownership-based, not role-based: a user can access a book, and everything derived from it, only if they own it or it is a demo book. Demo books cannot be deleted or re-processed through the API: a delete is refused for everyone (409 DEMO_BOOK), and a retry is allowed only to the owner of a book, which for a demo book is the seed account that nobody can log in to. A demo book is not closed to all writing, though: any user can ask questions about it and start a summary of it that does not exist yet. Its summaries are shared by all its readers; the questions stay each user’s own. Requests for resources of other users receive 404 so that their existence is not revealed.

# 8. User Interface Design

## 8.1 Wireframes

Low-fidelity wireframes of the key screens, drawn before the implementation. Registration uses the same layout as login. The Contents tab is a list of chapters, and the chapter reader is a single text column in which the cited passage is highlighted.

The screens as implemented (10.12.2026; the interface is in English, Section 4.4):

- **Log in and Create an account:** email and password, a link to the other form, and an error message when the request is refused. After success the library opens.
- **Header (every page after login):** the name of the application, which leads to the library, the user’s email and Log out.
- **Library:** “My books” with the upload field (drop a book or choose a file; EPUB or PDF, up to 50 MB) and under it the note on rights and privacy (FR-015), above the user’s books, and “Demo library” with the shared public-domain books. Every book is a card with title, author, status, format and number of words; the list refreshes itself while a book is being processed. An upload opens the new book’s page. Upload and processing status share this page and the book page; there is no separate upload screen (Figure 6).
- **Book page:** a link back to the library; title, author, status, format, number of words and chapters, and “Demo book” for a demo book; Delete for an own book, with a confirmation in the page (“Delete this book with its summaries and answers? This cannot be undone.”), unavailable while the book is being processed. While the book is processed, the stage and a progress bar beside an animation of a book being read, with the number of chapters that have their notes during that stage (FR-012); when it ends, “Book processed” for a moment. After a failure, the message and Retry. Below, four tabs:
  - **Summary:** Length (5 or 15 minutes) and Language (English or Montenegrin; one choice with “Answer in” of the Ask tab, English until the first choice and remembered by the browser); Generate summary when that summary does not exist yet, then “Waiting in the queue” or “Writing the summary” with an animation; the finished summary starts with the number of key ideas, words and minutes, then the overview, the summary of every chapter and the key ideas beside it (between the overview and the chapters on a narrow screen), each key idea a link to its chapter in the reader.
  - **Contents:** the chapters in order with title, word count and Front matter or Back matter where it applies; each one opens the chapter in the reader. For a book without detected chapters, a note above the list says that it is divided into parts of about 5,000 words (FR-005).
  - **Cost:** tokens and estimated cost by step (chapter notes, summary, embeddings, questions) and in total (FR-013).
  - **Ask:** the user’s earlier questions about the book, oldest first, then the question field with “Answer in” (English or Montenegrin, the same choice as Language in the Summary tab) and Ask (Enter sends). An answer shows its citations as numbers in the accent colour, and under it every citation with its number, chapter, page (PDF) and quote; a number and a citation both open the reader. An answer that the book does not give is set apart and has no citations.
- **Chapter reader:** one column of text with the chapter’s title, links to the previous and the next chapter, and a link back (“Back to the answer” after a citation, otherwise “Back to the book”) that stays visible while the chapter is read. Opened from a citation, it highlights the cited passage with the citation’s number, marks the quote in it and scrolls to it.

*(Diagram in the Word version of the specification.)*

*Figure 4. Log in*

*(Diagram in the Word version of the specification.)*

*Figure 5. Library: private books and demo library*

*(Diagram in the Word version of the specification.)*

*Figure 6. Upload and processing status*

*(Diagram in the Word version of the specification.)*

*Figure 7. Book page, Summary tab*

*(Diagram in the Word version of the specification.)*

*Figure 8. Book page, Ask tab with cited passages*

## 8.2 Navigation Flow

Screens marked \[auth\] require a logged-in user; an unauthenticated request is redirected to the login page.

As implemented: /login and /register for a visitor; after login or registration the library (/) [auth]. From the library a book card or an upload opens the book page (/books/{id}) [auth], whose tabs switch in the page. A key idea or an entry of the Contents tab opens the chapter reader (/books/{id}/chapters/{position}) [auth]; a citation opens the same page with the cited passage (?chunk=…&cite=…&quote=…&question=…). From the reader, the previous and next chapter, and back to the book page at the answer or the chapter that was open (the browser’s Back does the same). Deleting a book returns to the library. Log out ends the session and loads the login page anew, so nothing of the previous user’s pages is kept. Every page has its own address, so it can be reloaded and shared with a user who may open it.

*(Diagram in the Word version of the specification.)*

*Figure 9. Navigation flow*

## 8.3 Design Guidelines

- **Principle:** a calm reading interface. Text first, few colours, generous spacing.

- **Component library:** Tailwind CSS with shadcn/ui components (buttons, tabs, alerts, badges, cards, progress bars, skeletons, toasts). There are no dialogs: the deletion of a book is confirmed in the page.

- **Colours:** background \#FFFFFF, surface \#F4F6FA, text \#2B3550, muted text \#8A93A8, accent \#2F5BD3 (actions, links, citations), success \#2E8B57, warning \#B7791F, error \#C0392B. The muted text \#8A93A8 has a contrast of 3.1:1 on white, so it is used only for large text, icons and placeholders; small secondary text uses \#626C84 (5.3:1, WCAG AA).

- **Typography:** a system sans-serif for the interface; summaries and book text at 17 px with a line height of 1.6 and a maximum line length of about 70 characters.

- **Spacing:** 4 px base unit (Tailwind scale); cards with 8 px corner radius.

- **Citations:** always shown as numbered markers in the accent colour; the same number identifies the citation under the answer and the passage in the reader.

- **Feedback:** progress indicators for jobs, skeletons while loading, toasts for errors with a retry action.

# 9. Technology Stack

The stack follows the one suggested in the project brief, except for the LLM: the brief names the Claude API, but the mentors provide no Claude key and asked for open-source models (Appendix E). Versions are the major versions in use; the exact versions of the frontend are pinned in package-lock.json, the backend names version ranges in pyproject.toml, and the images are named in the Dockerfiles and in docker-compose.yml.

| **Layer**          | **Technology**                            | **Version**       | **Justification**                                                                                                                                   |
|--------------------|-------------------------------------------|-------------------|-----------------------------------------------------------------------------------------------------------------------------------------------------|
| Frontend           | Next.js (App Router) + React + TypeScript | 16.x / 19.x / 5.x | Suggested in the brief; file-based routing; large ecosystem; type safety.                                                                           |
| Styling            | Tailwind CSS + shadcn/ui                  | 4.x               | Fast, consistent UI without writing a design system.                                                                                                |
| Backend            | Python + FastAPI                          | 3.12 / 0.115+     | Suggested in the brief; best library support for parsing and LLM work; automatic OpenAPI docs; async I/O.                                           |
| Validation         | Pydantic                                  | 2.x               | Request validation and validation of structured LLM output.                                                                                         |
| Database | PostgreSQL + pgvector | 17 / 0.8 | Relational data and vector search in one database; one service fewer than a dedicated vector store. Docker Compose runs the image pgvector/pgvector:0.8.7-pg17; Railway’s pgvector template runs PostgreSQL 18 with the same pgvector 0.8.7, and a dump of it restores into 17 (docs/deploy.md). |
| ORM and migrations | SQLAlchemy + Alembic                      | 2.x / 1.x         | Standard for FastAPI; versioned schema migrations.                                                                                                  |
| Job queue | ARQ + Redis | 0.26+ / 7.x | Small async queue with retries; fits async FastAPI and the async LLM client. Railway’s Redis is 8.x. |
| EPUB parsing | zipfile + BeautifulSoup + lxml | – / 4.x / 5.2+ | Reads the package (OPF), spine and navigation from the archive; XHTML to clean text. EbookLib is not used (Appendix D). |
| PDF parsing        | PyMuPDF                                   | 1.24+             | Text with position and font size, needed to remove headers and footers and to detect headings. AGPL licence accepted by the mentors (Appendix E).   |
| LLM | Open-weight models through an OpenAI-compatible API (OpenAI Python SDK); Ollama locally | current | The mentors asked for open-source models. A smaller model for chapter notes and a stronger model for the book summary and Q&A; model names, server address and key are configuration. Locally the defaults are Gemma 3 (4B and 12B) in Ollama; the deployed application uses Gemma 4 through OpenRouter (google/gemma-4-26b-a4b-it for chapter notes, google/gemma-4-31b-it for the summary and the answers; docs/deploy.md). The pair was kept after the evaluations; why, and what was not compared, is in Appendix D (Models). |
| Embeddings | BAAI bge-m3 | 1,024 dimensions | Open source and multilingual, so Montenegrin questions work on English books; small enough to run on a CPU (Ollama locally); same vector size as planned, so the schema does not change. On the deployed application it is called through OpenRouter (baai/bge-m3) with one fixed provider (Appendix D). |
| Auth               | JWT (PyJWT) + Argon2id                    | –                 | Stateless authentication; modern password hashing. Confirmed by the mentors.                                                                        |
| Testing | pytest, Playwright | – | Unit and integration tests for the backend; end-to-end tests of the interface in a real browser on the built images, with the models faked. The frontend has no unit tests of its own. |
| Code quality       | Ruff, ESLint, Prettier                    | –                 | Consistent style, checked in CI.                                                                                                                    |
| DevOps             | Docker Compose, GitHub Actions, Caddy, Railway | –            | Same images locally and on the demo host; CI on every pull request; Railway proposed by the mentors for hosting, with HTTPS included.                |
| Version Control    | Git + GitHub                              | –                 | Feature branches, pull requests and review.                                                                                                         |

# 10. Testing Strategy

## 10.1 Testing Levels

| **Level**               | **Scope**                                                                                                                         | **Tools**                                             | **Responsibility**                        |
|-------------------------|-----------------------------------------------------------------------------------------------------------------------------------|-------------------------------------------------------|-------------------------------------------|
| Unit Tests | Critical logic: EPUB and PDF clean-up, chapter detection, chunking and sentence splitting, chapter notes, the summary’s word plan and validation, answers and citation verification, cost calculation, retries of the LLM client. | pytest, with fake LLM and embedding clients. The frontend has no unit tests (Section 9). | The developer who writes the module |
| Contract | The parse_book and pipeline contracts (docs/contracts/): the validators that the worker and the API run on every result. Required on every pull request. | pytest: backend/tests/parsing/test_contract.py, backend/tests/pipeline/test_contract.py | Both developers (shared files) |
| Integration | API endpoints against a test database; the worker’s jobs (processing, summaries, embeddings, the embedding of existing books, the daily dump) with the models replaced by fakes; ownership rules; caching; database constraints and migrations. | pytest with httpx on the FastAPI application, PostgreSQL 17 with pgvector 0.8.7 (a service container in CI) | Both developers, each for their endpoints |
| E2E Tests | In CI: the happy path (log in → upload → summary → question → open citation, with a log-out and a log-in, TC-001) and six tests of single behaviours (the key ideas panel, an answer when the history fails to load, the way back from the reader, a fresh start after log-out, one output language for the Summary and the Ask tab that is still chosen after a reload, the note in the Contents tab of a book without detected chapters), in Chromium against the built Docker images, with the real parser and chunker and fake models (frontend/e2e/). By hand: the demo flow of 10.3 on the deployed application with real models (frontend/e2e-live/demo-flow.spec.ts). | Playwright | Daris Velović |
| Manual | Exploratory testing of the UI; Montenegrin output read by both developers; processing of the three test books with real model calls (backend/scripts/pipeline_notes_try.py, pipeline_embed_try.py, pipeline_qa_try.py, and the deployed application). There is no written checklist. | Scripts, the deployed application | Both developers |
| Q&A evaluation | 30 questions over the three test books: retrieval, answers, citations and the distance threshold (FR-011). | backend/scripts/pipeline_qa_try.py; report docs/reports/week3-qa.md | Dino Đerekerac |
| Faithfulness evaluation | Manual check of sampled summary claims against the source (FR-016). | backend/scripts/pipeline_faithfulness.py, spreadsheets; report docs/reports/faithfulness.md | Dino Đerekerac leads, both label |

Automated tests never call a real LLM or embedding service. Real model calls are made only in manual runs and in the evaluations, and their tokens and cost are recorded.

**Number of tests (11.12.2026):** 1,117 pytest tests, of them 26 of the parser contract and 68 of the pipeline contract (1,101 on main; the 16 others test the faithfulness script and come with FR-016), and 7 Playwright tests in CI. GitHub Actions runs all of them on every pull request and every push to main (Section 4.6); the last run on main passed all of them.

**Test books (public domain):**

| **\#** | **Book**                                                       | **Format and source**                    | **Why it was chosen**                                                                                                                                   |
|--------|----------------------------------------------------------------|------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------|
| 1      | Pride and Prejudice, Jane Austen                               | EPUB, Project Gutenberg (ebook no. 1342) | Clean case: 61 numbered chapters and a proper table of contents. Also the main book for the demo.                                                       |
| 2      | The Prince, Niccolò Machiavelli (translated by W. K. Marriott) | Text-based PDF, Planet eBook, 194 pages  | Typical PDF problems: running footer with the title on every page, page numbers, words hyphenated across lines, a long introduction before 26 chapters. |
| 3      | Meditations, Marcus Aurelius                                   | EPUB, Project Gutenberg (ebook no. 2680) | Hard case: divided into twelve “books” of numbered paragraphs instead of ordinary chapters, with a long introduction and notes.                         |

## 10.2 Test Cases

Status on 11.12.2026. Pass means that the automated tests in the last column check the expected output and pass in CI; test files are under backend/tests/ unless the path says otherwise.

| **Test ID** | **Requirement** | **Input**                                                         | **Expected Output**                                                     | **Status** | **Test** |
|-------------|-----------------|-------------------------------------------------------------------|-------------------------------------------------------------------------|------------|----------|
| TC-001      | FR-001          | Valid email and password on login                                 | Session cookie set, redirect to library                                 | Pass       | api/test_auth.py; frontend/e2e/happy-path.spec.ts |
| TC-002      | FR-001          | Wrong password                                                    | 401, generic error message                                              | Pass       | api/test_auth.py |
| TC-003      | FR-002          | Valid EPUB file                                                   | 202, book created, job queued                                           | Pass       | api/test_upload.py |
| TC-004      | FR-002          | .docx file, or .pdf extension with wrong signature                | 415 UNSUPPORTED_FILE_TYPE                                               | Pass       | api/test_upload.py (note 1) |
| TC-005      | FR-002, FR-014  | Same file uploaded twice by one user                              | Existing book returned, no new job                                      | Pass       | api/test_upload.py |
| TC-006      | FR-003, FR-005  | Test book 1 (EPUB)                                                | Expected number of chapters and titles; licence boilerplate removed     | Pass       | parsing/test_books.py, parsing/test_epub.py |
| TC-007      | FR-004          | PDF with running headers, page numbers and hyphenated line breaks | Headers and page numbers removed; hyphenated words joined               | Pass       | parsing/test_pdf.py, parsing/test_books.py |
| TC-008      | FR-004          | Scanned PDF without text layer                                    | Job fails with NO_TEXT_LAYER and a clear message                        | Pass       | parsing/test_pdf.py, worker/test_process_book_failures.py |
| TC-009      | FR-005          | Book without chapter markers                                      | Split into parts; chapters_detected = false                             | Pass       | parsing/test_chapters_fallback.py, parsing/test_parser.py; frontend/e2e/contents-parts.spec.ts (the note in the Contents tab) |
| TC-010      | FR-006          | Chapter with paragraphs of mixed length                           | No chunk crosses a chapter or cuts a paragraph; sizes within limits     | Pass       | pipeline/test_chunking.py, pipeline/test_contract.py |
| TC-011      | FR-008          | Request 5-minute summary in Montenegrin for an English book       | Summary in Montenegrin, length within ±15 % of target                   | Pass       | pipeline/test_summary.py (note 2) |
| TC-012      | FR-008, FR-014  | Same summary requested twice                                      | Second response from cache; no new usage records                        | Pass       | api/test_summaries.py (note 3) |
| TC-013      | FR-009          | Generated summary                                                 | Every key idea references an existing chapter                           | Pass       | pipeline/test_summary.py |
| TC-014      | FR-011          | Question answered by the book                                     | Answer with at least one citation; every quote found in its chunk       | Pass       | api/test_questions.py, pipeline/test_qa.py |
| TC-015      | FR-011          | Question the book cannot answer                                   | answerable = false; no invented answer; no citations                    | Pass       | api/test_questions.py, pipeline/test_qa.py |
| TC-016      | FR-011          | Model returns a quote that is not in the chunk (fake)             | Citation rejected; unsupported statement removed                        | Pass       | pipeline/test_qa.py |
| TC-017      | FR-012          | LLM service fails three times during processing (fake)            | Job and book marked failed; retry continues from the last finished step | Pass       | llm/test_client.py, worker/test_pipeline_stages.py |
| TC-018      | FR-013          | Known token counts and price table                                | Correct cost per call and per book                                      | Pass       | llm/test_pricing.py, llm/test_client.py |
| TC-019      | FR-015          | User B requests a book of user A                                  | 404 BOOK_NOT_FOUND                                                      | Pass       | api/test_library.py |
| TC-020      | FR-015          | User tries to delete a demo book                                  | Request rejected; book unchanged                                        | Pass       | api/test_delete_book.py |

**Result: 20 Pass, 0 Pending.**

Notes:

1. TC-004: the test refuses a .txt and a .mobi file, a file without an extension, and a .pdf or .epub whose first bytes are not those of a PDF or an EPUB; a .docx is refused by its extension in the same way, but is not one of the cases. A .docx renamed to .epub has the ZIP signature of an EPUB and is refused later, by the parser (the job fails with a parser error).
2. TC-011: the automated tests use a fake model; they check the language instruction (Latin script, ijekavian), that an answer with Cyrillic is refused, and the ±15 % rule. The output of a real model was checked on the deployed application: the three 5-minute Montenegrin summaries of the English test books have 948 to 1,070 words (target 1,100, ±15 % is 935 to 1,265) and no Cyrillic (docs/reports/faithfulness/meta.json). A Montenegrin summary may fail at the first try (issue #60, FR-008).
3. TC-012: the test asks for a ready summary and checks that it is returned with status 200, that no job is created and that nothing is queued, so no model is called and no usage record can be written.
4. Each test case names one or two files; the test functions are named after what they check, for example test_wrong_password_and_unknown_email_get_the_same_answer (TC-002), test_parse_error_fails_job_and_book (TC-008), test_an_invented_quote_removes_its_statement (TC-016), test_retried_job_continues_with_the_missing_notes (TC-017), test_book_of_another_user_looks_like_it_does_not_exist (TC-019) and test_demo_book_cannot_be_deleted (TC-020).

## 10.3 Acceptance Criteria

The project is complete and ready for demonstration when all of the following are true. Status on 11.12.2026, the day of the feature freeze:

- In a live demo on the deployed application, a user uploads a public-domain book, receives a 5-minute summary in Montenegrin and in English, asks three questions and gets answers with clickable citations that open the cited passage. **Met, with one risk:** the whole flow ran on Railway twice (07–08.12.2026, frontend/e2e-live/demo-flow.spec.ts), but both times the Montenegrin summary failed at the first try and was made at the second (issue #60, open).
- The team presents its measured faithfulness rate for 2–3 public-domain books and the cost per book. **Met:** 94.0 % of 150 claims over three books and two languages, and the cost per book (FR-016, docs/reports/faithfulness.md).
- All Must Have requirements (FR-001 to FR-016) are implemented. **Met;** the Should Have FR-017 as well. Known gaps are in the Result rows of FR-011 and FR-016 and in the README.
- Failure cases are handled: unsupported file, scanned PDF, unanswerable question and API failure each produce a clear message and no broken state. **Met:** TC-004, TC-008, TC-015 and TC-017, and the end-to-end test of an answer when the question history fails to load.
- Automated tests for the critical logic pass in CI. **Met:** 1,117 pytest tests and 7 Playwright tests (10.1).
- The repository has a README (how to run locally, architecture overview, known limitations) and contains no secrets. **Met** for the README of main; its final version is in pull request #77. No .env file and no API key is in the repository (checked on 10.12.2026); keys are only in the local .env files and in Railway’s variables.
- Both team members can explain any part of the code and the design decisions. **To be shown at the presentation.**

# 11. Project Plan

## 11.1 Milestones

| **Milestone**                          | **Deliverables**                                                                                                                                                           | **Target Date** |
|----------------------------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------|-----------------|
| M1: Specification and parsing (Week 1) | This document approved by the mentor; repository and project skeleton; EPUB and PDF parsing with chapter detection on 3 test books; data model; job queue.                 | 20.11.2026      |
| M2: Summarisation pipeline (Week 2)    | Main flow works end to end (happy path): chunking, chapter notes, book summary with length and language options, caching, cost tracking; first deployment of the skeleton. | 27.11.2026      |
| M3: Q&A with citations (Week 3)        | Embeddings and retrieval; grounded answers with verified citations; summary UI with links from key ideas to chapters; failure paths; automated tests for critical logic.   | 04.12.2026      |
| M4: Evaluation and demo (Week 4)       | Faithfulness evaluation and short report; UX polish; deployed application on Railway; README. Feature freeze on 11.12.2026; after it only fixes and rehearsal.               | 11.12.2026      |
| Final presentation                     | 10-minute presentation and live demo on the deployed application.                                                                                                          | 14.12.2026, around 18:00 |

## 11.2 Team Responsibilities

Both members are full-stack developers. Work is split into two tracks that touch different parts of the code base, so the members rarely edit the same files. Each member reviews the other’s pull requests, which also ensures that both can explain all of the code.

| **Member**     | **Primary Role**                   | **Key Responsibilities**                                                                                                                                                                                                                                                                                                                                             |
|----------------|------------------------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| Dino Đerekerac | Track A: document and LLM pipeline | Week 1: EPUB and PDF parsing, chapter detection, parser tests. Week 2: chunking, chapter notes, prompts, choice of the open-weight models (test of Montenegrin output). Week 3: embeddings, retrieval, grounded Q&A, citation verification. Week 4: faithfulness evaluation and report. Specification sections 1, 2, 3, 8, 10.                                                                                                      |
| Daris Velović  | Track B: platform, API and UI      | Week 1: repository skeleton, Docker Compose, data model and migrations, job queue, upload and status. Week 2: LLM client with usage recording, caching, summary endpoints and UI, first deployment on Railway. Week 3: Q&A and reader UI with clickable citations, failure paths, end-to-end test. Week 4: deployment, README, UX polish. Specification sections 4, 5, 6, 7, 9. |
| Both           | Shared                             | Parser contract, weekly integration, code review, weekly progress report, sections 11–12, final presentation and demo.                                                                                                                                                                                                                                               |

## 11.3 Risk Assessment

| **Risk**                                           | **Probability** | **Impact** | **Mitigation**                                                                                                                                                          |
|----------------------------------------------------|-----------------|------------|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| Summaries contain claims the book does not support | High            | High       | Prompts restricted to the provided text; summaries built only from chapter notes; faithfulness measured in Week 4 and reported honestly; unsupported examples analysed. |
| Messy PDFs break parsing or chapter detection      | High            | Medium     | Three varied test books from Week 1; fallback to fixed-size parts; EPUB as the primary demo format; limitations documented.                                             |
| Open-weight models summarise less faithfully than the planned Claude models | Medium | High | Models compared on the test books in Week 2–3 before the final choice; the strongest available model for the reduce step and Q&A; citations verified by the backend (FR-011); faithfulness measured and reported honestly. |
| No usable place to run the models for the demo (Railway has no GPU; free tiers have low limits) | High | High | Provider-independent client (any OpenAI-compatible server); provider question raised with the mentors; demo books processed in advance and cached; requests throttled to the provider’s limits; Ollama on a developer machine as a fallback for processing. |
| LLM cost higher than expected (if a paid provider is used) | Low | Medium | Caching from the start; smaller model for the map step; cost recorded per call; cost cap per book; fakes in automated tests. |
| Scope creep (stretch goals started too early)      | High            | Medium     | Stretch goals only after the Definition of Done is met; weekly check against this document with the mentor.                                                             |
| LLM or embedding service rate limits or outage     | High            | High       | Retries with back-off; limited concurrency; resumable jobs; demo books processed in advance and cached.                                                                 |
| Weak or inconsistent Montenegrin output            | High            | Medium     | Models chosen with a Montenegrin test; explicit language instructions in the prompt; both members review Montenegrin summaries; examples included in the evaluation.    |
| Deployment problems close to the demo              | Medium          | High       | Skeleton deployed on Railway in Week 2; same Docker images locally and on Railway; feature freeze on 11.12.2026, three days before the presentation.                     |
| Team member unavailable                            | Medium          | High       | Clear contracts between tracks; pull-request reviews keep both members familiar with all code; weekly tracker shows blockers early.                                     |
| Copyright issues with uploaded books               | Low             | High       | Uploads private to the uploader; demo library only public domain; no public launch without legal review.                                                                |

## 11.4 Future Work

What is deliberately left for after the presentation. None of it is needed for the Definition of Done; the stretch goals of Section 1.3 are repeated here with what the four weeks showed about them.

**For the reader**

- A closing message at the end of a summary: two or three sentences that say what to take from the book, as Blinkist ends its summaries. It needs a change of the summary prompt and new summaries, and the summaries of the demo books are not generated again after the faithfulness sample was taken from them (FR-016).
- An audio version of the summary (stretch goal in 1.3). It would be one more step after the summary is stored.
- Remembering the place in the chapter reader, so that a book opens where the user stopped.
- More kinds of input: DOCX and plain text files, and a link to a web page. The parser contract already separates the file format from the rest of the pipeline, so a new format is a new reader behind parse_book, together with the upload check and the list of formats in the database.
- Flashcards from the key ideas, a comparison of two books, and scanned PDFs through OCR (stretch goals in 1.3, not started).

**For the system**

- Keeping the finished parts of a summary between the tries of its job. Today a summary starts again on every try (Section 4.5), so the requests of a failed try are paid for again.
- Streaming of an answer, so that the user reads it as it is written. Today the whole answer arrives at once, after about 3 seconds as a median (Section 4.1), and the application does not record that time.
- A session that can be ended on the server: there is no refresh token, and a token stays valid until it expires even after logout (Section 7.3).
- Slowing requests down to a known limit of the model provider, instead of only retrying after a refusal (Section 11.3, README).
- A request log without client addresses (today there is no request log at all), and a measurement of the time of every answer, to check the targets of Section 4.1 on real use.
- A comparison of models: the Q&A evaluation repeated with the deployed Gemma 4 models, then other open-weight models (for example Qwen, Llama or another Gemma size) on the same books with the same two evaluations (docs/reports/week3-qa.md, FR-016), before the models are changed (Appendix D, Models).

# 12. Revision History

| **Version** | **Date**   | **Author**                    | **Changes**                                    |
|-------------|------------|-------------------------------|------------------------------------------------|
| 1.0         | 20.11.2026 | Daris Velović, Dino Đerekerac | Initial version, submitted for mentor approval |
| 1.1         | 20.11.2026 | Daris Velović                 | Data model implemented: ON DELETE rules for chapter_summaries, key_ideas, citations and llm_usage.job_id; composite foreign key from chunks to chapters; decision on enumerated values (Appendix D) |
| 1.2 | 21.11.2026 | Daris Velović | Same-book rules enforced by the database: book_id and composite foreign keys on chapter_summaries, key_ideas and citations; CHECK that emails are stored in lower case; new rule that a citation references a chunk of the question’s book (6.3) |
| 1.3 | 21.11.2026 | Daris Velović | Job queue implemented: parser failures fail a job at once, other errors are retried up to 3 attempts (Appendix C); decisions on job retries and job results (Appendix D) |
| 1.4 | 21.11.2026 | Daris Velović | Authentication, upload and job status implemented: register response and EMAIL_TAKEN, cookie name and Secure rule (7.3); 503 QUEUE_UNAVAILABLE on upload (7.1, 7.2); books.file_path is relative to the storage directory (6.2); decisions on upload without a queue and on the login answer (Appendix D) |
| 1.5 | 23.11.2026 | Daris Velović, Dino Đerekerac | parse_book contract 1.1: a book without a metadata title keeps the uploaded file name as its title (6.2); decision on the book title (Appendix D). EPUB files are read with zipfile and BeautifulSoup instead of EbookLib (5.3, 9, Appendix B; decision in Appendix D) |
| 1.6 | 27.11.2026 | Daris Velović | Mentors’ answers recorded (Appendix E). Open-weight models through an OpenAI-compatible API instead of the Claude API, and bge-m3 instead of Voyage AI for embeddings (1.4, FR-010, FR-013, 5.3, 5.4, 9, 10, Appendix D). Hosting on Railway (4.2, 4.5, 5.3, 5.5). Authentication, PyMuPDF licence, evaluation sample size and English interface confirmed (FR-001, 4.4, 7.3, 9). Final presentation on 14.12.2026 and feature freeze on 11.12.2026 (11.1). New and changed risks (11.3) |
| 1.7 | 28.11.2026 | Dino Đerekerac | Proposal (Track A), adopted: book summary (reduce step) implemented. Input budget of 6,000 tokens, configurable, for models with an 8K context (FR-007); grouped reduce when the notes do not fit one request, word shares, validation and the soft length rule (FR-008); decisions on the grouped reduce and the summary length (Appendix D). Output of one request limited to 1,100 words and its input to the model context (8,192 by default), rules for the worker: no second validation, a skipped chapter fails, the length only warns (FR-008, Appendix D) |
| 1.8 | 02.12.2026 | Daris Velović | Proposal (Track B), to be agreed: embeddings through OpenRouter (baai/bge-m3) with a fixed provider instead of Ollama as one more Railway service (5.5, Appendix D). Questions are outside the cost cap per book (FR-017, Appendix D) |
| 1.9 | 04.12.2026 | Daris Velović | Proposal (Track B), to be agreed: questions API implemented. Rate limit of 30 questions per hour per user (4.2, 7.2); POST /questions described in full: 409 BOOK_NOT_READY also for a ready book with a passage without an embedding, 502 LLM_REQUEST_FAILED for a request the model refuses, 500 INTERNAL_ERROR, nothing stored on failure (7.2); response of GET /questions defined: the user’s own questions with citations, the latest 100, oldest first (7.2); 502 added to the standard status codes (7.1) |
| 1.10 | 07.12.2026 | Dino Đerekerac | Proposal (Track A), adopted: Q&A evaluated on 30 questions over three books (docs/reports/week3-qa.md). Embeddings: batches of 32, the same model and provider for chunks and questions, vectors scaled to length 1 (FR-010). Answers: the citation check with normalised quotation marks and dashes keeps the chunk's original quote, a statement without a verified citation is removed, the context budget (context − 1,450 tokens for the passages), and no distance threshold, because the calibration showed overlapping distances (FR-011). Questions (step qa) are outside the cost cap per book and protected by the rate limit of 30 questions per hour per user and the credit limit on the API key (FR-017) |
| 1.11 | 09.12.2026 | Daris Velović | Proposal (Track B), to be agreed: sections 4, 5, 6, 7 and 9 compared with the code on main and corrected where they said something else; no behaviour changes. 4.1: measurements on the deployed application next to the targets (processing 82–348 s, a 5-minute summary 21–52 s, a 15-minute summary 91–234 s, three of six over the 2-minute target; an answer in 3.3 s as a median and 8.1 s at the 95th percentile, over 30 questions). 4.2: no CORS configuration because there is one origin; the access log is turned off so that client addresses are not kept, and what still reaches the logs (a chapter title in one error message); where the client address comes from on Railway. 4.3: the worker’s concurrency is a constant, API and worker are scaled together on Railway. 4.5: tries and waits of a model call and of a job; processing continues where it stopped but a summary starts again on every try; abandoned jobs; what the daily dump is and what it does not cover. 4.6, 5.1, 5.3: packages instead of a service layer, the four CI jobs, where settings, prices and constants are; the LLM client does not hold prompts or validation. 5.4: the pipeline contract next to the parser contract. 5.5: deployed since 01.12.2026, PostgreSQL 18 and Redis 8 on Railway, migrations as the pre-deploy command. 6.2, 6.3: source_language comes from the file’s metadata and is not detected; jobs.params holds summary_id; CHECK constraints, defaults, lengths and ordinary indexes that were missing; llm_usage has one record per answered call; how a quote is compared and what is stored; when a book cannot be deleted (DEMO_BOOK, BOOK_BUSY). 7.1–7.3: 405 and the errors every endpoint can give; details of VALIDATION_ERROR; a table for DELETE /books/{id}; active_job is a processing job only; the 200 answer of a repeated upload; 503 cases of upload and retry; register, logout, me and health; token contents, the rule for the JWT secret, no revocation at logout; what any user may do with a demo book. 9: no Vitest (the frontend has end-to-end tests only), Gemma 4 through OpenRouter on the deployed application, no lock file for the backend. 11.4 (shared section): future work listed, from the stretch goals of 1.3, the known limitations and the comparison with Blinkist and ElevenReader |
| 1.12 | 10.12.2026 | Dino Đerekerac | Proposal (Track A), to be agreed: faithfulness evaluation done (docs/reports/faithfulness.md). Method and result of FR-016: 150 claims of the 5-minute summaries of three books, 94.0 % supported (English 96.0 %, Montenegrin 92.0 %), none unsupported, agreement of the labellers 18/20 (Cohen’s kappa 0.69) |
| 1.13 | 10.12.2026 | Dino Đerekerac | Proposal (Track A), to be agreed: sections 1, 2, 3, 8 and 10 in their final state, as the application works at the feature freeze. 1.3: status at the freeze, what is done and what is not (the stretch goals). 2.2: no landing page for a guest. 3: FR-001 to FR-017 compared with the code on main: the book title without metadata (FR-003), the PDF metadata (FR-004), chapter detection and the “Part N” fallback (FR-005), sentence boundaries and abbreviations in chunking (FR-006), which chapters get notes, sections, checks and the retry of chapter notes (FR-007), the models of the deployed application, local defaults and measurements (FR-007, FR-008, FR-010, FR-011), the token limit of an embedding batch (FR-010), JSON answers, their retry and the numbering of citations, the threshold left off and why, and a Result row with the Q&A evaluation (FR-011), stages, progress and polling (FR-012), usage records and prices (FR-013), a summary is not continued between tries (FR-014), deleting a book (FR-015), the measured share of the cost cap (FR-017); use cases UC-001 to UC-003 as the interface works. 8: the screens and the navigation as implemented, colours and type size of the code. 10: testing levels with the real tools and numbers of tests, status and test file of TC-001 to TC-020 (all Pass), status of the acceptance criteria. Rows 1.7 and 1.10 marked as adopted. Updated on 11.12.2026 after the merges of that day: the defect of FR-003 is fixed (#82); one output language for the Summary and the Ask tab (#69), the line of numbers above a summary and the note under the upload (#71), the note for a book without detected chapters (#73) and the animations of processing and of a summary (#85) in FR-005, FR-008, FR-012, FR-015, the use cases and 8.1; two new end-to-end tests and the numbers of tests in 10.1–10.3 |
| 1.14 | 14.12.2026 | Dino Đerekerac | Proposal (Track A), to be agreed: pipeline contract 1.2 (PR #57). A quote that is not in the passages even after the normalisation is shortened to its longest verbatim run of whole words, if at most 2 words are left out, none of them is next to the run in the passage and no negation of the passage is next to the run on a side where words are left out; otherwise it is rejected as before. The limit that remains (a word at an end replaced by one that is not a negation is cut off) is stated (FR-011) |

# Appendices

## A. Glossary

| **Term**                   | **Definition**                                                                      |
|----------------------------|-------------------------------------------------------------------------------------|
| Grounding                  | Making the model answer only from supplied source text                              |
| Hallucination              | A statement produced by the model that the source does not support                  |
| Claim                      | One statement in a summary that can be checked against the book as true or false    |
| Top-k retrieval            | Returning the k passages most similar to the question (k = 8 by default)            |
| Cosine similarity          | Measure of how close two embeddings are; used to rank passages                      |
| HNSW                       | Index type in pgvector for fast approximate nearest-neighbour search                |
| Idempotent                 | Safe to run again: repeating a step gives the same result without duplicates        |
| Happy path                 | The main scenario in which everything works as expected                             |
| Public domain              | Works no longer protected by copyright, for example books from Project Gutenberg    |
| Front matter / back matter | Parts of a book before and after the main text: title page, preface, index, licence |

## B. References

- AI-DEV 2026, Team Project Proposals, Project 4: bookcrunch.ai (project brief, evaluation criteria and Definition of Done)

- Software Specification Document template, DevelopersLab, Coinis

- Project repository: https://github.com/DinoDj123/bookcrunchai

- Project Gutenberg, source of public-domain books: https://www.gutenberg.org

- Planet eBook, source of the PDF test book: https://www.planetebook.com

- OpenAI API reference (Chat Completions, the API spoken by the model servers): https://platform.openai.com/docs/api-reference

- Ollama documentation (local models, OpenAI compatibility): https://docs.ollama.com

- BAAI bge-m3 embedding model: https://huggingface.co/BAAI/bge-m3

- Railway documentation: https://docs.railway.com

- FastAPI documentation: https://fastapi.tiangolo.com

- Next.js documentation: https://nextjs.org/docs

- pgvector: https://github.com/pgvector/pgvector

- ARQ job queue: https://arq-docs.helpmanual.io

- PyMuPDF documentation: https://pymupdf.readthedocs.io

- Beautiful Soup documentation: https://www.crummy.com/software/BeautifulSoup/bs4/doc/

## C. Additional Diagrams

Book status and job status:

| **Object**       | **States and transitions**                                                                                    |
|------------------|---------------------------------------------------------------------------------------------------------------|
| Book             | uploaded → processing → ready. From processing the book can go to failed; retry moves it back to processing.  |
| Process-book job | queued → running (stages: parsing → chunking → embedding → chapter notes) → done, or failed: at once when the parser rejects the file, after 3 attempts on other errors. |
| Summary          | queued → running → ready, or failed. A ready summary is permanent (cache).                                    |

Sequence for a question (FR-011):

1.  The browser sends the question to POST /books/{id}/questions.

2.  The API checks ownership and that the book is ready.

3.  The API embeds the question and reads the 8 nearest chunks of the book from pgvector.

4.  The API sends the question and the numbered passages to the LLM.

5.  The API validates the structured answer and verifies every quote against its chunk.

6.  The API stores the question, answer, citations and usage, and returns the answer.

7.  The browser shows the answer; selecting a citation opens the chapter reader at the cited chunk.

## D. Design Decision Log

Significant decisions and the alternatives that were rejected.

| **Decision**       | **Chosen**                                                                | **Alternatives rejected and why**                                                                                                                                         |
|--------------------|---------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| Back-end structure | Modular monolith plus one worker                                          | Microservices: too much overhead for two developers. Pipeline inside the request: lost on timeout or restart.                                                             |
| Job queue          | ARQ with Redis                                                            | Celery: more configuration than the project needs. FastAPI background tasks: no retries, jobs lost on restart. RQ: synchronous and does not run natively on Windows.      |
| Vector storage     | pgvector in PostgreSQL                                                    | Dedicated vector store: one more service to run and keep in sync, with no benefit at this data size.                                                                      |
| Embedding model    | Open-source multilingual model BAAI bge-m3 (1,024 dimensions), served through an OpenAI-compatible embeddings endpoint: Ollama locally, OpenRouter (baai/bge-m3) on the demo host, with the same key, retries and usage records as the LLM. OpenRouter serves the model from more than one provider, so one is fixed (EMBEDDING_PROVIDER, DeepInfra) and no other is tried: vectors of the chunks and of the questions come from the same server | Ollama as one more Railway service (planned in 1.6): the Trial plan allows 5 services and all 5 are used. Letting OpenRouter choose the provider: the providers do not promise the same vectors for the same text (precision, server settings), and a mix would not show as an error, only as worse retrieval. English-only model: Montenegrin questions would not match English passages. Voyage AI (chosen in 1.0–1.5): a paid API, and the mentors asked for open-source models. multilingual-e5-large: also 1,024 dimensions, kept as a fallback. Loading the model inside the API and the worker (sentence-transformers): a much larger image and the model in memory twice. |
| Summarisation      | Chapter notes once per book, then one reduce step per length and language | Summarising the chapters again for every length and language: several times the cost. Whole book in one request: too large and too costly, and less reliable.             |
| Reduce over the input budget | Groups of consecutive chapters summarised in parallel, then one request for the overview and the key ideas from the chapter summaries | Cutting or shortening the notes to fit one request: later chapters would be summarised from less. A larger budget only for the reduce step: does not fit models with an 8K context. Summaries of summaries in several levels: more requests and more loss, not needed for books of this size. |
| Output of one reduce request | At most 1,100 words (the whole 5-minute summary); the input is limited so that input and answer fit the context (8,192 tokens by default) | No limit: a 15-minute summary in one answer needs about 6,800 tokens and does not fit an 8K context, and small models break long JSON answers. 900 words: even a 5-minute summary of a short book would need two requests. |
| Summary length | ±15 % is a soft rule: one retry, then accepted with a logged warning | A hard rule: a faithful summary would fail and be paid for again only because the model miscounted words. |
| Cost cap per book (FR-017) | 0.35 USD by default. Measured on 30.11.2026 with Gemma 4 through OpenRouter at its listed prices: “The Prince” (47,600 words) used 53,946 input and 12,154 output tokens for the chapter notes (about 0.007 USD) and 0.005 to 0.008 USD for one 5-minute summary. Estimated from that: about 0.10 USD for the largest test book (125,900 words) with all four summaries, so the cap is about three times that. The cap is a fuse against a loop or a wrongly priced model; it counts everything processing a book ever cost (chapter notes, embeddings, summaries). Questions (step qa: the embedding of the question and the answer) are outside it since 02.12.2026: they are recorded in llm_usage but neither refused by the cap nor counted in it, and are limited by the rate limit of the questions endpoint and the credit limit on the API key. To be looked at again when the final models are chosen. | Counting questions in the cap: the questions of all readers of a demo book add to one sum, so the book would refuse questions, and then new summaries, after a few hundred of them. 2.00 USD (the temporary value): about 150 times the measured cost, so it would not stop anything in time. 0.50 USD: more room than the estimates need. 0.25 USD: a very large book (about 500,000 words, estimated at 0.30 USD with all four summaries) could stop half-way. |
| Models             | Smaller model for chapter notes, stronger model for reduce and Q&A. On the deployed application (OpenRouter, one key): google/gemma-4-26b-a4b-it, a mixture-of-experts model, for the chapter notes (LLM_MODEL_FAST) and google/gemma-4-31b-it for the summary and the answers (LLM_MODEL_STRONG); locally gemma3:4b and gemma3:12b in Ollama. Kept after the evaluations: the 5-minute summaries made by this pair have no unsupported claim among the 150 checked (FR-016), and since a summary is written only from the chapter notes, the result covers the notes model too. The notes are the step with the most tokens (the whole book: 0.0207 of the 0.0224 USD of processing Pride and Prejudice), so they use the model that costs 2.6 times less for input and 1.6 times less for output (backend/config/prices.json); one book with all four summaries uses 9.4 % to 21.3 % of the cost cap (docs/reports/faithfulness/cost_per_book.md). The Q&A evaluation (docs/reports/week3-qa.md: no wrong fact, all 9 unanswerable questions refused) ran locally with gemma3:12b and was not repeated with Gemma 4; on the deployed application the answers were timed (Section 4.1) but not graded again. Known weaknesses in Montenegrin (Croatian words and calques, rarely an ekavian form) are in the README | Strongest model everywhere: slower, and higher cost or rate-limit use for the step with the most tokens. Comparing other open-weight models (for example Qwen, Llama or another Gemma size) on the same books: not done within the project, so the choice is “measured and good enough within the budget”, not “the best of several” (11.4). |
| LLM provider       | Open-weight models through the OpenAI-compatible Chat Completions API (OpenAI Python SDK with a configurable base URL): Ollama locally, a hosted provider for the demo | Claude API (versions 1.0–1.5): the mentors provide no key and asked for open-source models. A provider-specific SDK: ties the code to one provider whose free tier may not be enough. Running the model inside the worker (transformers, llama.cpp): a very large image, and Railway has no GPU. |
| Citations          | Model returns chunk number and verbatim quote; backend verifies the quote | Trusting citations without checking: a wrong citation is worse than none. (The built-in citations feature of the Claude API, planned as an alternative, is no longer available with open-weight models.) |
| Authentication     | Email and password, JWT in httpOnly cookie (confirmed by the mentors)     | Anonymous sessions: simpler, but private books would be tied to one browser. Token in local storage: readable by scripts.                                                 |
| Caching scope      | Per user and book                                                         | Sharing results between users who upload the same file: saves cost but complicates the privacy rules.                                                                     |
| Summary generation | POST /books/{id}/summaries saves the summary as “queued” and a generate_summary job; the worker runs the reduce step (FR-008), which checks every answer of the model and asks once more for an invalid one, and stores overview, chapter summaries and key ideas in one commit; the worker does not validate or call again, two invalid answers fail the summary (SUMMARY_INVALID), and a length outside ±15 % is stored and logged as a warning. A ready summary is answered from the database. The row is created with INSERT … ON CONFLICT DO NOTHING and then locked, so two requests at once make one summary and one job. A failed summary is queued again with a new job and leaves the book ready; only the newest job of a summary may write or fail it (an old job that comes back after being failed as stale does nothing). If the queue cannot be reached, the summary and its job stay queued and the next request hands the job to the queue. The reduce step has its own time limit (480 s, below the 600 s job timeout). Every reader of a demo book can request its summaries, which all its readers share; started summary jobs are limited per user (20 per hour), because a failing summary could otherwise be requested without end and use up the cost limit of a shared demo book | Generating inside the request: a reduce call on an open-weight model can take minutes and would be lost on a timeout. Generating all four summaries in process_book: four times the reduce cost for combinations nobody may ask for. Re-queuing the failed job under its own ID: the queue may still hold that ID, and the failed job is the record of what went wrong. Demo summaries only from the team: the demo would need a separate admin step. Removing the summary and job when the queue cannot be reached (as for uploads): another request may already have handed the same job to the queue, so the removal could delete a job that is about to run. |
| File storage       | Local disk volume (a Railway volume on the backend service)               | Object storage (S3): one more service and client library for a small demo. Files in PostgreSQL: changes the upload, the worker and the data model, and makes the database much larger. |
| Status updates     | Polling                                                                   | WebSockets or server-sent events: more moving parts for little gain.                                                                                                      |
| Deployment         | Railway, as proposed by the mentors: Caddy as the only public service in front of the frontend and the backend; API and worker in one backend service that owns the volume (proposed, to be confirmed by the team) | One Linux VM with Docker Compose (versions 1.0–1.5): replaced by the mentors’ choice. Frontend and API on separate public Railway domains: cross-origin cookies. API and worker as separate Railway services: a volume can be attached to one service only, so the worker could not read the uploaded files. |
| Enumerated values  | VARCHAR columns with CHECK constraints; allowed values in Python enums    | PostgreSQL ENUM types: adding a value needs ALTER TYPE in a migration. No database check at all: invalid values would only be caught by the application.                 |
| Same-book links | book_id plus composite foreign keys, for example (chapter_id, book_id) → chapters (id, book_id) | Check in the application only: a bug could link a citation or key idea to another user’s book and show its text (privacy, FR-015). Database trigger: harder to read and test than a foreign key. |
| Job retries | Parser failures (unsupported, damaged, protected or scanned file, parser bug, parser running over 5 minutes) fail the job at once; other errors (database, network) are retried by ARQ, 3 attempts in total. A scheduled task fails jobs left “running” by a worker that died, so a book never stays in “processing” (4.5) | Retrying every failure 3 times: the same file fails the same way, so the user would only wait longer for the same message. Own retry loop in the task: repeats what ARQ does and does not survive a worker restart. |
| Job results | Kept only in PostgreSQL; ARQ stores no result in Redis (keep_result = 0) and the ARQ job ID is the job’s UUID | Keeping ARQ results: a second copy of the status, and a kept result blocks queuing the same job ID again, which retrying a failed job needs. |
| LLM client | One wrapper (app.llm) for every LLM call, through the OpenAI SDK to any OpenAI-compatible server. It retries by itself, 3 attempts with 2 s and 4 s back-off on 429, 5xx, timeouts and answers that the provider broke off before their end (finish reason error, which OpenRouter returns with status 200), with the SDK’s own retries switched off; a rejected request (other 4xx) or a refusal (refusal text or finish reason content_filter) is not retried. After each successful call it writes the llm_usage row in its own transaction; a server that returns no token counts is recorded with zero tokens. A reasoning model’s thinking at the start of the text (&lt;think&gt;…&lt;/think&gt;) is removed. The embedder (embeddings endpoint, FR-010) shares the cost limit, the retries and the usage record with it. Before each call, except a call of step qa, it sums the book’s recorded cost without the questions and refuses with COST_LIMIT_EXCEEDED at or over BOOK_COST_LIMIT_USD; calls already in flight are not counted, so a book can pass the limit by at most LLM_MAX_CONCURRENCY calls. A model without a price in backend/config/prices.json (0 for a free model) is refused before the call. Failures reach the worker as LLMError with a code (COST_LIMIT_EXCEEDED, LLM_UNAVAILABLE, LLM_REQUEST_FAILED) and a retryable flag | SDK retries: not visible in our code and not testable without a network. Usage written in the job’s transaction: lost when the job fails, although the money is spent. Reserving cost before a call so the limit is exact: needs an estimate of output tokens and locking for a temporary limit. Fallback to another model on refusal: complicates cost records and makes results depend on which model answered. |
| Upload when the queue is down | The book, its job and the stored file are removed and the API answers 503 QUEUE_UNAVAILABLE; the user uploads again | Keeping the book with a job nobody will run: it would stay “uploaded” forever, and uploading the file again would only return that stuck book (FR-014). Enqueuing before the database commit: the worker could look for a job that is not saved yet. |
| Login answer | The same 401 INVALID_CREDENTIALS for an unknown email and a wrong password, and a password hash is checked in both cases | Separate messages or a faster answer for unknown emails: would reveal which addresses have an account. |
| Book title without metadata | The parser reports `title_from_metadata = False` and the worker keeps the title set at upload (the cleaned original file name) | Parser falls back to the stored file name: files are stored as `<uuid>.<ext>`, so the title would be a UUID. Passing the original file name to `parse_book()`: changes the function's signature (contract 2.0) for a value the database already has. |
| EPUB reading | Python’s zipfile module and BeautifulSoup with the lxml parser read the package file, the spine and the navigation directly | EbookLib (named in versions 1.0–1.4): no control over which error becomes which parser error code, no help with the element-level anchors that chapter splitting needs, and one more dependency under the AGPL licence for about 80 lines of package and navigation reading. |

## E. Questions for the Mentor

Answered by the mentors on 27.11.2026:

| **\#** | **Question**                                                                                                       | **Answer**                                                                                                           |
|--------|--------------------------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------------------|
| 1      | Is email and password login with JWT the expected approach, or is a simpler way of identifying users acceptable?   | Yes, email and password login with JWT stays (7.3).                                                                  |
| 2      | Where should the application be deployed, and is a server provided?                                                | Railway (https://railway.com). Coinis would provide further infrastructure if development continues after the programme (5.5). |
| 3      | Are API keys and a budget provided for the Claude API? Is a second paid API (Voyage AI) acceptable for embeddings? | No Claude API key is provided; use open-source models (5.3, 9, Appendix D).                                          |
| 4      | PyMuPDF is licensed under AGPL. Is that acceptable for this project?                                               | Yes, acceptable for this project. A public launch would still need a licence review.                                 |
| 5      | Is a sample of at least 25 claims per book enough for the faithfulness evaluation?                                 | Yes, 25 claims per book and language is enough (FR-016).                                                             |
| 6      | Are the milestone dates in 11.1 correct, and when is the final demo?                                               | Final presentation on 14.12.2026, around 18:00 (11.1).                                                               |
| 7      | Is an English-only interface acceptable if summaries and answers are available in Montenegrin?                     | Yes, an English-only interface is fine for the MVP (4.4).                                                            |

Open:

| **\#** | **Question**                                                                                                       | **Current assumption**                                                                                               |
|--------|--------------------------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------------------|
| 8      | Railway has no GPUs, so the models must run at a hosting provider of open-weight models (for example Groq, OpenRouter or Together), whose free tiers allow about one book per day. Is a small budget or a provider key available, or should the team stay on free tiers? | Free tiers; demo books processed in advance and cached; Ollama on a developer machine as a fallback for processing |
| 9      | Who pays for the Railway usage during the programme (trial credit, team account, or a Coinis account)?             | The team starts on a trial or Hobby account; the mentors are told the expected monthly cost                          |
| 10     | A user who uploads the same file as a demo book gets a separate copy: it is processed and summarised again, so the same book is paid for twice. Should an upload that is identical to a demo book open the demo book instead? (Results are not shared between ordinary users' uploads, for privacy, Appendix D.) | Separate copies, as in FR-014 (results cached per user and book); each copy stays under the cost limit per book (FR-017) |
