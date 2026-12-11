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
  /** The first letter of the user's email, drawn in a circle in front of the question. */
  initial: string;
  /** The answer whose sources are shown: it has the accent border and the Sources card. */
  selected?: boolean;
  /** Called when the user asks to see this answer's sources. */
  onSelect?: () => void;
  /** Called when one of the answer's citations is opened. */
  onOpenCitation?: () => void;
};

/** "2 passages · The Second Book": how many passages the answer cites, and from which chapters. */
function sourcesSummary(answer: Answer): string {
  const count = answer.citations.length;
  const chapters = [...new Set(answer.citations.map((citation) => citation.chapter_title))];
  return `${count} ${count === 1 ? "passage" : "passages"} · ${chapters.join(", ")}`;
}

/**
 * One question with its answer (FR-011), as a white card: the markers [n] in the text become
 * numbers in the accent colour, and a number opens the chapter reader at the cited passage.
 *
 * The citations themselves (number, chapter, page for a PDF, quote) are the Sources card. It is
 * shown for one answer at a time, the selected one, and it is part of that answer's article: from
 * 1024 px it stands in the second column of the Ask tab, next to the answer; narrower, under it.
 * The article spans both columns for that, and takes its columns from the tab (subgrid). When
 * the sources are the taller of the two, the answer's card grows to their height.
 *
 * An answer without citations (answerable false) is set apart: it says that the book does not
 * seem to answer the question, which is not an answer from the book.
 */
export function AnswerView({
  bookId,
  answer,
  language,
  initial,
  selected = false,
  onSelect,
  onOpenCitation,
}: Props) {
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
      className="flex scroll-mt-4 flex-col gap-4 lg:col-span-2 lg:grid lg:grid-cols-subgrid"
    >
      <div
        className={cn(
          "panel min-w-0 p-4 sm:px-6 sm:py-5.5",
          selected && "border-primary ring-primary ring-1",
        )}
      >
        <div className="mb-3.5 flex items-start gap-3">
          <span
            aria-hidden="true"
            className="bg-accent-soft text-primary flex size-7 shrink-0 items-center justify-center rounded-full text-xs font-bold"
          >
            {initial}
          </span>
          <p className="mt-px font-serif text-[1.1875rem] leading-snug font-semibold break-words whitespace-pre-line">
            {answer.question}
          </p>
        </div>

        {answer.answerable ? (
          <div className="flex flex-col gap-3 sm:ml-10">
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
                    <CitationNumber position={part.position} className="hover:bg-primary/80" />
                  </Link>
                );
              })}
            </p>
            <p className="text-muted-foreground text-[0.8125rem]">
              {sourcesSummary(answer)} ·{" "}
              {selected ? (
                <>
                  <span className="lg:hidden">shown below</span>
                  <span className="max-lg:hidden">shown on the right</span>
                </>
              ) : (
                <button
                  type="button"
                  onClick={onSelect}
                  className="text-primary focus-visible:ring-ring/50 rounded font-semibold underline underline-offset-4 outline-none focus-visible:ring-3"
                >
                  show
                </button>
              )}
            </p>
          </div>
        ) : (
          <div className="bg-surface flex gap-3 rounded-lg px-4 py-3.5 sm:ml-10">
            <SearchX aria-hidden className="text-muted-foreground mt-0.5 size-5 shrink-0" />
            <div className="flex flex-col gap-0.5 text-sm">
              <p className="font-semibold">Not answered by the book</p>
              <p lang={lang} className="text-muted-foreground break-words whitespace-pre-line">
                {answer.answer}
              </p>
            </div>
          </div>
        )}
      </div>

      {answer.answerable && selected && (
        <div className="panel flex min-w-0 flex-col gap-3.5 p-5 lg:col-start-2 lg:self-start">
          <div className="flex items-baseline justify-between gap-3">
            <h2 className="font-serif text-lg font-semibold">Sources</h2>
            <span className="text-muted-foreground text-[0.8125rem]">for the selected answer</span>
          </div>
          <ol aria-label="Citations" className="flex flex-col gap-3.5">
            {answer.citations.map((citation) => (
              <li key={citation.position}>
                {/* The whole citation is one link to the passage in the reader. */}
                <Link
                  href={citationHref(bookId, answer.id, citation)}
                  onClick={remember}
                  className="group hover:border-input focus-visible:ring-ring/50 flex flex-col gap-2 rounded-lg border p-3.5 outline-none focus-visible:ring-3"
                >
                  <span className="flex items-center gap-2">
                    <CitationNumber position={citation.position} className="shrink-0" />
                    <span className="text-primary min-w-0 text-sm font-semibold break-words">
                      {citation.chapter_title}
                      {citation.page_start !== null && (
                        <span className="text-muted-foreground font-normal">
                          {" "}
                          · p. {citation.page_start}
                        </span>
                      )}
                    </span>
                  </span>
                  {/* The quote is from the book, in the book's language, which may not be the
                      answer's; it is left unmarked. */}
                  <q className="font-serif text-[0.96875rem] leading-[1.55] break-words italic">
                    {citation.quote}
                  </q>
                  <span className="text-primary text-[0.8125rem] font-semibold group-hover:underline group-hover:underline-offset-4">
                    Open in reader →
                  </span>
                </Link>
              </li>
            ))}
          </ol>
        </div>
      )}
    </article>
  );
}
