"use client";

import { SearchX } from "lucide-react";
import Link from "next/link";

import { CitationNumber } from "@/components/ask/CitationNumber";
import { questionAnchor, rememberQuestion } from "@/lib/question-anchor";
import { type Answer, type AnswerLanguage, answerParts, citationHref } from "@/lib/questions";
import { cn } from "@/lib/utils";

type Props = {
  bookId: string;
  answer: Answer;
  language: AnswerLanguage;
  /** The answer the address points to (#question-<id>), shown a little apart from the rest. */
  current?: boolean;
  /** Called when one of the answer's citations is opened. */
  onOpenCitation?: () => void;
};

/**
 * One question with its answer (FR-011): the markers [n] in the text become numbers in the
 * accent colour, and under the answer every citation shows its number, chapter, page (PDF) and
 * quote. A number and a citation both open the chapter reader at the cited passage.
 *
 * An answer without citations (answerable false) is set apart: it says that the book does not
 * seem to answer the question, which is not an answer from the book.
 */
export function AnswerView({ bookId, answer, language, current = false, onOpenCitation }: Props) {
  const lang = language === "cnr" ? "cnr-Latn" : "en";
  const citations = new Map(answer.citations.map((citation) => [citation.position, citation]));
  // Before the reader opens, the address of this page gets the answer's anchor, so Back (in the
  // browser or in the reader) returns to this answer.
  const remember = () => {
    rememberQuestion(answer.id);
    onOpenCitation?.();
  };

  return (
    <article
      id={questionAnchor(answer.id)}
      aria-label={`Question: ${answer.question}`}
      className={cn(
        "flex scroll-mt-4 flex-col gap-3 rounded-lg p-4",
        current ? "ring-primary/40 bg-surface ring-2" : "bg-surface",
      )}
    >
      <p className="text-base font-medium break-words whitespace-pre-line">{answer.question}</p>

      {answer.answerable ? (
        <>
          <p lang={lang} className="reading-text break-words whitespace-pre-line">
            {answerParts(answer.answer, answer.citations).map((part, index) => {
              if (part.kind === "text") return <span key={index}>{part.text}</span>;
              const citation = citations.get(part.position)!;
              return (
                <Link
                  key={index}
                  href={citationHref(bookId, answer.id, citation)}
                  onClick={remember}
                  aria-label={`Citation ${part.position}: ${citation.chapter_title}`}
                  className="focus-visible:ring-ring/50 mx-0.5 rounded outline-none focus-visible:ring-3"
                >
                  <CitationNumber position={part.position} className="hover:bg-primary/20" />
                </Link>
              );
            })}
          </p>

          <ol aria-label="Citations" className="flex flex-col gap-2 border-t pt-3">
            {answer.citations.map((citation) => (
              <li key={citation.position}>
                <Link
                  href={citationHref(bookId, answer.id, citation)}
                  onClick={remember}
                  className="group hover:bg-background focus-visible:ring-ring/50 -mx-2 flex gap-3 rounded-md px-2 py-1.5 outline-none focus-visible:ring-3"
                >
                  <CitationNumber position={citation.position} className="mt-0.5 shrink-0" />
                  <span className="flex min-w-0 flex-col gap-0.5">
                    <span className="text-primary text-sm break-words group-hover:underline group-hover:underline-offset-4">
                      {citation.chapter_title}
                      {citation.page_start !== null && (
                        <span className="text-muted-foreground"> · p. {citation.page_start}</span>
                      )}
                    </span>
                    {/* The quote is from the book, in the book's language, which may not be the
                        answer's; it is left unmarked. */}
                    <q className="text-muted-foreground text-sm break-words">{citation.quote}</q>
                  </span>
                </Link>
              </li>
            ))}
          </ol>
        </>
      ) : (
        <div className="border-muted-foreground/40 flex gap-3 rounded-md border border-dashed bg-white p-3">
          <SearchX aria-hidden className="text-muted-foreground mt-0.5 size-5 shrink-0" />
          <div className="flex flex-col gap-1">
            <p className="text-muted-foreground text-sm font-medium">Not answered by the book</p>
            <p lang={lang} className="break-words whitespace-pre-line">
              {answer.answer}
            </p>
          </div>
        </div>
      )}
    </article>
  );
}
