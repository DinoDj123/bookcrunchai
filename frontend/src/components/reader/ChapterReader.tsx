"use client";

import Link from "next/link";
import { useParams, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";

import { CitationNumber } from "@/components/ask/CitationNumber";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Skeleton } from "@/components/ui/skeleton";
import { errorMessage } from "@/lib/api";
import { type ChapterText, type Chunk, getBook, getChapter } from "@/lib/books";
import { chapterAnchor } from "@/lib/chapter-anchor";
import { questionAnchor } from "@/lib/question-anchor";
import { findQuote, paragraphSegments, type Span } from "@/lib/quote";
import { cn } from "@/lib/utils";

const KIND_LABEL: Record<string, string> = {
  front_matter: "Front matter",
  back_matter: "Back matter",
};

/** The id of the cited quote in the page, to scroll to it. */
const QUOTE_ID = "cited-quote";

function passageId(chunkId: string): string {
  return `passage-${chunkId}`;
}

/** What a citation link asks the reader to show (lib/questions.ts, citationHref). */
type Cited = { chunkId: string; number: number | null; quote: string; questionId: string | null };

function citedFrom(search: URLSearchParams): Cited | null {
  const chunkId = search.get("chunk");
  if (!chunkId) return null;
  const number = Number(search.get("cite"));
  return {
    chunkId,
    number: Number.isInteger(number) && number > 0 ? number : null,
    quote: search.get("quote") ?? "",
    questionId: search.get("question"),
  };
}

export function ReaderSkeleton() {
  return (
    <div className="flex flex-col gap-4" aria-busy="true" aria-label="Loading the chapter">
      <Skeleton className="h-5 w-40" />
      <Skeleton className="h-8 w-2/3" />
      <Skeleton className="h-64 w-full max-w-[70ch]" />
    </div>
  );
}

/** One passage: its paragraphs, and when it is the cited one, a highlight with the citation's
 *  number and the quote marked inside it. */
function Passage({
  chunk,
  cited,
  quote,
  showPage,
}: {
  chunk: Chunk;
  cited: Cited | null;
  quote: Span | null;
  showPage: boolean;
}) {
  const paragraphs = paragraphSegments(chunk.text, quote);
  // A quote across paragraphs is marked in each of them; the page scrolls to where it starts.
  const firstMarked = paragraphs.findIndex((segments) => segments.some((s) => s.marked));
  return (
    <div
      id={passageId(chunk.id)}
      className={cn(
        "flex scroll-mt-4 flex-col gap-4",
        cited && "border-primary bg-primary/5 -mx-4 rounded-r-lg border-l-4 px-4 py-3",
      )}
    >
      {showPage && (
        <p className="text-muted-foreground text-xs tracking-wide uppercase">
          Page {chunk.page_start}
        </p>
      )}
      {cited?.number && (
        <p className="text-primary flex items-center gap-2 text-sm font-medium">
          <CitationNumber position={cited.number} />
          Cited passage
        </p>
      )}
      {paragraphs.map((segments, index) => (
        <p key={index}>
          {segments.map((segment, part) =>
            segment.marked ? (
              <mark
                key={part}
                id={index === firstMarked ? QUOTE_ID : undefined}
                className="bg-primary/20 text-foreground rounded-sm px-0.5"
              >
                {segment.text}
              </mark>
            ) : (
              <span key={part}>{segment.text}</span>
            ),
          )}
        </p>
      ))}
    </div>
  );
}

/**
 * The chapter reader (section 8.1): one column of the chapter's text at reading size, 17 px with
 * a line height of 1.6 and about 70 characters to a line (section 8.3, the reading-text style).
 *
 * Opened from a citation (UC-003, step 4), the address names the passage (`chunk`), the number
 * of the citation (`cite`), its quote and the answer it belongs to (`question`). The passage is
 * highlighted and scrolled into view, and the quote is marked inside it. The quote is looked for
 * with whitespace collapsed, as the backend checked it (lib/quote.ts); should it still not be
 * found, the whole passage stays highlighted.
 */
export function ChapterReader() {
  const { id: bookId, position } = useParams<{ id: string; position: string }>();
  const search = useSearchParams();
  const cited = citedFrom(search);
  const [chapter, setChapter] = useState<ChapterText | null>(null);
  const [bookTitle, setBookTitle] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const validPosition = /^\d+$/.test(position);

  useEffect(() => {
    if (!validPosition) return;
    let ignore = false;
    Promise.all([getChapter(bookId, Number(position)), getBook(bookId)])
      .then(([loadedChapter, book]) => {
        if (ignore) return;
        setChapter(loadedChapter);
        setBookTitle(book.title);
      })
      .catch((caught) => {
        if (!ignore) setError(errorMessage(caught));
      });
    return () => {
      ignore = true;
    };
  }, [bookId, position, validPosition]);

  const citedChunk = chapter?.chunks.find((chunk) => chunk.id === cited?.chunkId) ?? null;
  const quote = citedChunk && cited ? findQuote(citedChunk.text, cited.quote) : null;

  // Bring the citation into view once the text is in the page: the quote if it was found,
  // otherwise its whole passage.
  const citedChunkId = citedChunk?.id ?? null;
  const quoteFound = quote !== null;
  useEffect(() => {
    if (!citedChunkId) return;
    const target = document.getElementById(quoteFound ? QUOTE_ID : passageId(citedChunkId));
    target?.scrollIntoView({ block: "center" });
  }, [citedChunkId, quoteFound]);

  // Back to the book page. Next.js keeps that page as the user left it (React Activity), so it
  // returns to the tab the reader was opened from: the Ask tab at the answer (AskTab focuses it
  // when the citation is opened), the summary of a key idea, or the Contents tab. Opened fresh
  // (a shared link, a reload), the page reads the anchor instead: the answer, or the chapter in
  // the Contents tab.
  const back = cited?.questionId
    ? { href: `/books/${bookId}#${questionAnchor(cited.questionId)}`, label: "Back to the answer" }
    : { href: `/books/${bookId}#${chapterAnchor(Number(position))}`, label: "Back to the book" };

  if (!validPosition || error) {
    return (
      <div className="flex flex-col gap-4">
        <Alert variant="destructive">
          <AlertDescription>{error ?? "This chapter does not exist in the book."}</AlertDescription>
        </Alert>
        <Link href={`/books/${bookId}`} className="text-primary w-fit underline underline-offset-4">
          Back to the book
        </Link>
      </div>
    );
  }
  if (!chapter) return <ReaderSkeleton />;

  return (
    <div className="flex flex-col gap-6">
      {/* Stays at the top of the window while the chapter is read: a citation opens the page
          scrolled to its passage, and the way back to the answer must not be left above it. The
          negative margins give the bar a background as wide as the highlighted passage and keep
          the page's spacing as it was. */}
      <nav className="bg-background sticky top-0 z-10 -mx-4 -my-2 flex flex-wrap items-baseline gap-x-3 gap-y-1 px-4 py-2 text-sm">
        <Link href={back.href} className="text-primary underline underline-offset-4">
          ← {back.label}
        </Link>
        {bookTitle && <span className="text-muted-foreground break-words">{bookTitle}</span>}
      </nav>

      <header className="flex flex-col gap-1">
        <p className="text-muted-foreground text-sm">
          {/* No number: positions count front matter too, so "Chapter 3" could be the first
              chapter of the book. */}
          {KIND_LABEL[chapter.kind] ?? "Chapter"}
        </p>
        <h1 className="text-2xl font-semibold break-words">{chapter.title}</h1>
      </header>

      {cited && !citedChunk && (
        <Alert>
          <AlertDescription>
            The cited passage is not in this chapter any more. The book may have been processed
            again.
          </AlertDescription>
        </Alert>
      )}

      {chapter.chunks.length === 0 ? (
        <p className="text-muted-foreground">This chapter has no text.</p>
      ) : (
        <article className="reading-text flex flex-col gap-4">
          {chapter.chunks.map((chunk, index) => (
            <Passage
              key={chunk.id}
              chunk={chunk}
              cited={chunk.id === citedChunk?.id ? cited : null}
              quote={chunk.id === citedChunk?.id ? quote : null}
              showPage={
                chunk.page_start !== null &&
                chunk.page_start !== chapter.chunks[index - 1]?.page_start
              }
            />
          ))}
        </article>
      )}

      <nav
        aria-label="Chapters"
        className="reading-text flex flex-wrap justify-between gap-4 border-t pt-4 text-sm"
      >
        {chapter.previous ? (
          <Link
            href={`/books/${bookId}/chapters/${chapter.previous.position}`}
            className="text-primary min-w-0 break-words underline underline-offset-4"
          >
            ← {chapter.previous.title}
          </Link>
        ) : (
          <span />
        )}
        {chapter.next && (
          <Link
            href={`/books/${bookId}/chapters/${chapter.next.position}`}
            className="text-primary min-w-0 text-right break-words underline underline-offset-4"
          >
            {chapter.next.title} →
          </Link>
        )}
      </nav>
    </div>
  );
}
