"use client";

import Link from "next/link";
import { useParams, useSearchParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { CitationNumber } from "@/components/ask/CitationNumber";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Skeleton } from "@/components/ui/skeleton";
import { errorMessage } from "@/lib/api";
import {
  type Chapter,
  type ChapterText,
  type Chunk,
  getBook,
  getChapter,
  listChapters,
} from "@/lib/books";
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
    <div
      className="panel flex flex-col gap-4 p-5 sm:p-10"
      aria-busy="true"
      aria-label="Loading the chapter"
    >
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
        "flex scroll-mt-20 flex-col gap-4",
        // The cited passage: the surface colour inside a thin line in the accent colour, a little
        // wider than the text, with its label sitting on the top edge.
        cited &&
          "bg-surface inset-ring-primary relative -mx-3 mt-2 rounded-lg px-3 pt-5 pb-4 inset-ring-[1.5px] sm:-mx-4.5 sm:px-4.5",
      )}
    >
      {cited?.number && (
        <p className="bg-primary absolute -top-2.5 left-3.5 flex h-5 items-center rounded-md px-2 font-sans text-[0.6875rem] font-bold text-white">
          {cited.number} · Cited passage
        </p>
      )}
      {showPage && (
        <p className="text-muted-foreground font-sans text-xs tracking-wide uppercase">
          Page {chunk.page_start}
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

/** The list of the book's chapters beside the text, from 640 px. It stays in the window while
 *  the chapter is read and scrolls by itself, starting at the open chapter. */
function ChapterList({
  bookId,
  bookTitle,
  chapters,
  position,
}: {
  bookId: string;
  bookTitle: string | null;
  chapters: Chapter[];
  position: number;
}) {
  const list = useRef<HTMLElement>(null);
  const open = useRef<HTMLAnchorElement>(null);

  // Only the list is moved, never the page: the page may be on its way to a cited passage.
  useEffect(() => {
    if (list.current && open.current) {
      list.current.scrollTop = open.current.offsetTop - list.current.clientHeight / 2;
    }
  }, [position, chapters]);

  return (
    <nav
      ref={list}
      aria-label="Contents"
      className="panel relative hidden w-44 shrink-0 flex-col gap-0.5 p-3 sm:sticky sm:top-4 sm:flex sm:max-h-[calc(100vh-2rem)] sm:overflow-y-auto lg:w-60"
    >
      <p className="text-muted-foreground mx-2.5 mt-1 mb-2.5 text-xs font-bold tracking-[0.06em] break-words uppercase">
        {bookTitle ? `${bookTitle} · Contents` : "Contents"}
      </p>
      {chapters.map((chapter) => {
        const current = chapter.position === position;
        return (
          <Link
            key={chapter.position}
            ref={current ? open : undefined}
            href={`/books/${bookId}/chapters/${chapter.position}`}
            aria-current={current ? "page" : undefined}
            className={cn(
              "hover:bg-surface flex gap-2 rounded-md px-2.5 py-1.5 text-sm",
              current && "bg-accent-soft hover:bg-accent-soft font-semibold",
            )}
          >
            <span
              className={cn(
                "w-5 shrink-0 tabular-nums",
                current ? "text-primary" : "text-muted-foreground",
              )}
            >
              {chapter.position}
            </span>
            <span className="min-w-0 break-words">{chapter.title}</span>
          </Link>
        );
      })}
    </nav>
  );
}

/**
 * The chapter reader (section 8.1): the chapter's text in a white card at reading size, in the
 * serif at 18 px with a line height of 1.6 and about 70 characters to a line (the reading-text
 * style), with the book's contents beside it from 640 px.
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
  // False when the parser found no chapters and cut the book into parts (FR-005).
  const [chaptersDetected, setChaptersDetected] = useState(true);
  // The book's chapters, for the list beside the text and for "Chapter 2 of 16". An extra: the
  // chapter is shown without them if they cannot be read.
  const [chapters, setChapters] = useState<Chapter[] | null>(null);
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
        setChaptersDetected(book.chapters_detected);
      })
      .catch((caught) => {
        if (!ignore) setError(errorMessage(caught));
      });
    return () => {
      ignore = true;
    };
  }, [bookId, position, validPosition]);

  useEffect(() => {
    let ignore = false;
    listChapters(bookId)
      .then((answer) => {
        if (!ignore) setChapters(answer.chapters);
      })
      .catch(() => {
        // See the comment at `chapters`.
      });
    return () => {
      ignore = true;
    };
  }, [bookId]);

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
      <div className="panel flex flex-col items-start gap-4 p-5 sm:p-6">
        <h1 className="font-serif text-2xl font-semibold">The chapter could not be opened</h1>
        <Alert variant="destructive">
          <AlertDescription>{error ?? "This chapter does not exist in the book."}</AlertDescription>
        </Alert>
        <Link
          href={`/books/${bookId}`}
          className="text-primary text-sm hover:underline hover:underline-offset-4"
        >
          ← Back to the book
        </Link>
      </div>
    );
  }
  if (!chapter) return <ReaderSkeleton />;

  // "Chapter 2 of 16" counts the chapters proper: positions count front and back matter too, so
  // by position the first chapter of a book could be "Chapter 3".
  const proper = chapters?.filter((entry) => entry.kind === "chapter") ?? [];
  const place = proper.findIndex((entry) => entry.position === chapter.position);
  const label =
    KIND_LABEL[chapter.kind] ??
    (place >= 0
      ? `${chaptersDetected ? "Chapter" : "Part"} ${place + 1} of ${proper.length}`
      : "Chapter");

  const fromAnswer = Boolean(cited?.questionId);

  return (
    <div className="flex items-start gap-5">
      {chapters && chapters.length > 0 && (
        <ChapterList
          bookId={bookId}
          bookTitle={bookTitle}
          chapters={chapters}
          position={chapter.position}
        />
      )}

      <div className="flex min-w-0 flex-1 flex-col gap-3.5">
        {/* Stays at the top of the window while the chapter is read: a citation opens the page
            scrolled to its passage, and the way back to the answer must not be left above it.
            The strip in the page's colour behind the bar hides the text that scrolls under it;
            the negative margin keeps the page's spacing as it was. */}
        <nav className="bg-surface sticky top-0 z-10 -my-2 py-2 text-sm">
          <div
            className={cn(
              "flex flex-wrap items-center justify-between gap-x-3 gap-y-1 rounded-lg px-3.5 py-2.5",
              fromAnswer ? "bg-accent-soft" : "panel",
            )}
          >
            {fromAnswer ? (
              <span className="flex items-center gap-2.5">
                {cited?.number && <CitationNumber position={cited.number} />}
                Opened from a citation in your answer
              </span>
            ) : (
              bookTitle && <span className="text-muted-foreground break-words">{bookTitle}</span>
            )}
            <Link
              href={back.href}
              className="text-primary font-semibold hover:underline hover:underline-offset-4"
            >
              ← {back.label}
            </Link>
          </div>
        </nav>

        {cited && !citedChunk && (
          <Alert>
            <AlertDescription>
              The cited passage is not in this chapter any more. The book may have been processed
              again.
            </AlertDescription>
          </Alert>
        )}

        <div className="panel px-4.5 pt-6 pb-5 sm:px-6 sm:pt-8 lg:px-14 lg:pt-10 lg:pb-8">
          <header className="mb-7 flex flex-col gap-1">
            <p className="text-primary text-[0.8125rem] font-semibold">{label}</p>
            <h1 className="font-serif text-[1.75rem] leading-tight font-semibold -tracking-[0.02em] break-words sm:text-[2.375rem]">
              {chapter.title}
            </h1>
          </header>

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

          {/* The way on is the main action; the way back is the quiet one. */}
          <nav
            aria-label="Chapters"
            className="mt-7 flex flex-wrap justify-between gap-3 border-t pt-5 text-sm font-semibold"
          >
            {chapter.previous ? (
              <Link
                href={`/books/${bookId}/chapters/${chapter.previous.position}`}
                className="hover:bg-surface flex min-h-10 max-w-full min-w-0 items-center rounded-lg border px-3.5 py-2 break-words"
              >
                ← {chapter.previous.title}
              </Link>
            ) : (
              <span />
            )}
            {chapter.next && (
              <Link
                href={`/books/${bookId}/chapters/${chapter.next.position}`}
                className="bg-primary hover:bg-primary/80 flex min-h-10 max-w-full min-w-0 items-center rounded-lg px-3.5 py-2 text-right break-words text-white"
              >
                {chapter.next.title} →
              </Link>
            )}
          </nav>
        </div>
      </div>
    </div>
  );
}
