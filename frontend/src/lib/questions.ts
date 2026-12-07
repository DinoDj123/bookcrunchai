// The question endpoints (specification 7.2; FR-011) with the shapes the API answers, and the
// link from a citation to the chapter reader.

import { apiFetch } from "@/lib/api";

export type AnswerLanguage = "en" | "cnr";

/** The same limits the API enforces; checked here first so a wrong question costs no request. */
export const MAX_QUESTION_LENGTH = 500;

export type Citation = {
  /** The number of the marker [position] in the answer. */
  position: number;
  chunk_id: string;
  chapter_position: number;
  chapter_title: string;
  /** Verbatim from the passage, up to how spaces and line breaks are written. */
  quote: string;
  /** The PDF page the passage starts on; null for EPUB. */
  page_start: number | null;
};

/** The answer of POST /questions. */
export type Answer = {
  id: string;
  question: string;
  /** Contains the markers [1], [2] … of the citations. */
  answer: string;
  /** False: the book does not answer the question; the answer says so and has no citations. */
  answerable: boolean;
  citations: Citation[];
};

/** One item of the history (GET /questions): the answer plus its language and time. */
export type AskedQuestion = Answer & { language: AnswerLanguage; created_at: string };

/** Why a question cannot be sent, or null if it can. */
export function questionProblem(question: string): string | null {
  const length = question.trim().length;
  if (length === 0) return "Type a question first.";
  if (length > MAX_QUESTION_LENGTH) {
    return `A question can have at most ${MAX_QUESTION_LENGTH} characters.`;
  }
  return null;
}

/** The user's questions about the book, oldest first (the latest 100). */
export function listQuestions(bookId: string): Promise<{ questions: AskedQuestion[] }> {
  return apiFetch(`/books/${bookId}/questions`);
}

/** Answers in up to about 15 seconds (section 4.1): the question is embedded, the passages are
 *  found and the model writes the answer. */
export function askQuestion(
  bookId: string,
  question: string,
  language: AnswerLanguage,
): Promise<Answer> {
  return apiFetch(`/books/${bookId}/questions`, {
    method: "POST",
    json: { question: question.trim(), language },
  });
}

/** The chapter reader at a cited passage: /books/<id>/chapters/<n>?chunk=…&cite=…&quote=…&question=…
 *  The reader highlights the passage, marks the quote in it and shows the citation's number;
 *  `question` lets it lead back to that answer in the Ask tab. */
export function citationHref(bookId: string, questionId: string, citation: Citation): string {
  const query = new URLSearchParams({
    chunk: citation.chunk_id,
    cite: String(citation.position),
    quote: citation.quote,
    question: questionId,
  });
  return `/books/${bookId}/chapters/${citation.chapter_position}?${query}`;
}

/** The parts of an answer: text, and the markers [n] that point to citation n. */
export type AnswerPart = { kind: "text"; text: string } | { kind: "marker"; position: number };

/** Splits an answer at its markers. The API guarantees that every marker has its citation
 *  (contract 11, validate_answer rule 3); a marker without one is left as text. */
export function answerParts(answer: string, citations: Citation[]): AnswerPart[] {
  const known = new Set(citations.map((citation) => citation.position));
  const parts: AnswerPart[] = [];
  let last = 0;
  for (const match of answer.matchAll(/\[(\d+)\]/g)) {
    const position = Number(match[1]);
    if (!known.has(position)) continue;
    if (match.index > last) parts.push({ kind: "text", text: answer.slice(last, match.index) });
    parts.push({ kind: "marker", position });
    last = match.index + match[0].length;
  }
  if (last < answer.length) parts.push({ kind: "text", text: answer.slice(last) });
  return parts;
}
