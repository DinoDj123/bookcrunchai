"use client";

import { ClockIcon, LightbulbIcon } from "lucide-react";
import Link from "next/link";

import { Button } from "@/components/ui/button";
import { type Summary, WORDS_PER_MINUTE } from "@/lib/summaries";

/** The interface is in English (specification 4.4), so only the generated text is marked with
 *  the language of the summary: screen readers then read Montenegrin text with the right voice. */
function langOf(summary: Summary): string {
  return summary.language === "cnr" ? "cnr-Latn" : "en";
}

/** "7 key ideas · 1,104 words · about 5 min to read", the line above the overview. */
function summaryNumbers(summary: Summary): string {
  const minutes = Math.max(1, Math.round(summary.word_count / WORDS_PER_MINUTE));
  const ideas = summary.key_ideas.length;
  return [
    ...(ideas > 0 ? [`${ideas} key ${ideas === 1 ? "idea" : "ideas"}`] : []),
    `${summary.word_count.toLocaleString("en")} words`,
    `about ${minutes} min to read`,
  ].join(" · ");
}

/** Text from the model as paragraphs: a blank line starts a new one. */
function Paragraphs({ text }: { text: string }) {
  return (
    <div className="reading-text flex flex-col gap-4">
      {text
        .split(/\n\s*\n/)
        .filter((paragraph) => paragraph.trim() !== "")
        .map((paragraph, index) => (
          <p key={index} className="whitespace-pre-line">
            {paragraph.trim()}
          </p>
        ))}
    </div>
  );
}

/** The text of a finished summary (FR-008): the overview and the summary of every chapter, in
 *  the serif at reading size. */
export function SummaryBody({ summary }: { summary: Summary }) {
  const lang = langOf(summary);
  return (
    <div className="flex flex-col gap-8 px-4 pt-5 pb-3 sm:px-10 sm:pt-8 sm:pb-6">
      <section aria-labelledby="summary-overview" className="flex flex-col gap-3.5">
        {/* What the reader gets, before the text: how many key ideas and how long it takes. */}
        <p className="text-muted-foreground flex items-center gap-1.5 text-[0.8125rem]">
          <ClockIcon aria-hidden="true" className="size-3.5 shrink-0" />
          {summaryNumbers(summary)}
        </p>
        <h2 id="summary-overview" className="font-serif text-[1.375rem] font-semibold">
          Overview
        </h2>
        <div lang={lang}>
          <Paragraphs text={summary.overview} />
        </div>
      </section>

      <section aria-labelledby="summary-chapters" className="flex flex-col">
        <h2 id="summary-chapters" className="mb-3.5 font-serif text-[1.375rem] font-semibold">
          Chapter by chapter
        </h2>
        {summary.chapters.map((chapter, index) => (
          <article
            key={chapter.chapter_position}
            className="reading-text flex gap-3.5 border-t py-3.5"
          >
            {/* The place in this summary, not in the book: the book's positions count front
                matter too. */}
            <span
              aria-hidden="true"
              className="bg-surface text-muted-foreground flex size-7 shrink-0 items-center justify-center rounded-md font-sans text-[0.8125rem] font-bold"
            >
              {index + 1}
            </span>
            <div className="min-w-0">
              <h3 className="mt-px mb-1.5 text-lg leading-snug font-semibold break-words">
                {chapter.title}
              </h3>
              <div lang={lang}>
                <Paragraphs text={chapter.content} />
              </div>
            </div>
          </article>
        ))}
      </section>
    </div>
  );
}

type SideProps = {
  bookId: string;
  summary: Summary;
  /** Opens the Ask tab. */
  onAsk: () => void;
};

/**
 * What stands next to a summary: its key ideas (FR-009), each with a link to its chapter, and an
 * invitation to ask the book. Beside the text (from 1024 px) the column stays at the top of the
 * window while the page scrolls. It is never taller than the window then, and the key ideas
 * scroll by themselves: a list longer than the window would otherwise show its end only when the
 * page reaches the end of the summary. Narrower, the column comes after the summary.
 */
export function SummarySide({ bookId, summary, onAsk }: SideProps) {
  const lang = langOf(summary);
  const titles = new Map(
    summary.chapters.map((chapter) => [chapter.chapter_position, chapter.title]),
  );
  return (
    <div className="flex flex-col gap-4 lg:sticky lg:top-4 lg:max-h-[calc(100vh-2rem)]">
      {summary.key_ideas.length > 0 && (
        <aside
          aria-labelledby="summary-key-ideas"
          className="panel flex min-h-0 flex-col gap-3.5 p-5 lg:overflow-y-auto"
        >
          <h2
            id="summary-key-ideas"
            className="flex items-center gap-2 font-serif text-lg font-semibold"
          >
            <LightbulbIcon aria-hidden="true" className="text-primary size-4" />
            Key ideas
          </h2>
          <ol className="flex flex-col gap-2.5">
            {summary.key_ideas.map((idea, index) => (
              <li key={index} className="bg-surface flex flex-col gap-1.5 rounded-lg px-3.5 py-3">
                <span lang={lang} className="font-serif text-[0.96875rem] leading-normal">
                  {idea.text}
                </span>
                {/* Selecting a key idea opens its chapter in the reader (FR-009). */}
                <Link
                  href={`/books/${bookId}/chapters/${idea.chapter_position}`}
                  className="text-primary w-fit text-[0.8125rem] font-semibold hover:underline hover:underline-offset-4"
                >
                  {titles.get(idea.chapter_position) ?? "Source chapter"} →
                </Link>
              </li>
            ))}
          </ol>
        </aside>
      )}

      {/* In a low window beside the text the key ideas get all the room; the Ask tab is still
          one click away. */}
      <section
        aria-labelledby="summary-question"
        className="panel flex shrink-0 flex-col gap-2.5 p-5 lg:[@media(max-height:36rem)]:hidden"
      >
        <h2 id="summary-question" className="font-serif text-lg font-semibold">
          Have a question?
        </h2>
        <p className="text-muted-foreground text-sm">
          Ask the book and get an answer with the passages it comes from.
        </p>
        <Button className="h-[2.375rem] font-semibold" onClick={onAsk}>
          Ask this book
        </Button>
      </section>
    </div>
  );
}
