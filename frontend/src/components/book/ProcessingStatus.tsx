"use client";

import { useEffect, useState } from "react";

import { ReadingAnimation } from "@/components/book/ReadingAnimation";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import { type ActiveJob, type Book, isInProgress, listChapters, needsNotes } from "@/lib/books";

/** How long the finished picture stays before the section goes away. */
const FINISHED_FOR_MS = 2500;

/** "chapter_notes" -> "Chapter notes". The stages are shown as the API names them; the page
 *  keeps no list of its own, so a stage added to the pipeline appears without a change here. */
function stageLabel(job: ActiveJob | null): string {
  if (job?.stage) {
    const words = job.stage.replaceAll("_", " ");
    return words.charAt(0).toUpperCase() + words.slice(1);
  }
  return job?.status === "running" ? "Starting" : "Waiting in the queue";
}

type NotesCount = { done: number; total: number };

/**
 * How many chapters have their notes, of those that get notes. The job reports only a percentage,
 * but every chapter's notes are stored as soon as they are written, so the list of chapters
 * (has_notes) gives the real count. It is read again whenever the percentage changes while
 * `active`, which in the notes stage happens when a chapter is finished. Null until the first
 * answer; the last count is kept afterwards, for the finished picture.
 */
function useNotesCount(bookId: string, active: boolean, progress: number): NotesCount | null {
  const [count, setCount] = useState<NotesCount | null>(null);

  useEffect(() => {
    if (!active) return;
    let ignore = false;
    listChapters(bookId)
      .then(({ chapters }) => {
        if (ignore) return;
        const withNotes = chapters.filter((chapter) => needsNotes(chapter.kind));
        setCount({
          done: withNotes.filter((chapter) => chapter.has_notes).length,
          total: withNotes.length,
        });
      })
      .catch(() => {
        // The count is an extra: the stage and the percentage are shown without it.
      });
    return () => {
      ignore = true;
    };
  }, [bookId, active, progress]);

  return count;
}

/**
 * True for a moment after a book that was being processed on this page has become ready, so
 * the picture can come to rest instead of vanishing in the middle of a movement. A book that
 * was already ready when the page was opened never shows it.
 */
function useJustFinished(inProgress: boolean, ready: boolean): boolean {
  const [phase, setPhase] = useState<"idle" | "working" | "finished">(
    inProgress ? "working" : "idle",
  );
  // Follows the book's status while rendering (React: "adjusting state when a prop changes").
  if (inProgress && phase !== "working") setPhase("working");
  if (!inProgress && phase === "working") setPhase(ready ? "finished" : "idle");

  useEffect(() => {
    if (phase !== "finished") return;
    const timer = setTimeout(() => setPhase("idle"), FINISHED_FOR_MS);
    return () => clearTimeout(timer);
  }, [phase]);

  return phase === "finished";
}

type Props = {
  book: Book;
  /** The job being polled; null if the book has none. */
  job: ActiveJob | null;
  retrying: boolean;
  onRetry: () => void;
};

/** What is happening to a book that is not ready (FR-012): the stage and progress of its job
 *  while it runs, and the reason with a Retry button when it failed. Nothing for a ready book,
 *  except for the moment right after its processing has finished. */
export function ProcessingStatus({ book, job, retrying, onRetry }: Props) {
  const inProgress = isInProgress(book.status);
  const finished = useJustFinished(inProgress, book.status === "ready");
  const writingNotes = inProgress && job?.stage === "chapter_notes";
  const notes = useNotesCount(book.id, writingNotes, job?.progress ?? 0);

  if (inProgress || finished) {
    const progress = finished ? 100 : (job?.progress ?? 0);
    // Only where it is true: before the notes stage no chapter is being worked on.
    let counter: string | null = null;
    if (notes && notes.total > 0) {
      if (finished) counter = `${notes.total} of ${notes.total} chapters`;
      else if (writingNotes) counter = `${notes.done} of ${notes.total} chapters`;
    }
    return (
      <section
        aria-labelledby="processing"
        className="panel flex flex-col gap-3.5 px-4 pt-4 pb-5 sm:px-6 sm:pt-6 sm:pb-7"
      >
        <h2 id="processing" className="font-serif text-[1.3125rem] font-semibold">
          Processing the book
        </h2>
        {/* The picture has its own plate in the surface colour; the picture itself is unchanged. */}
        <div className="bg-surface rounded-lg pt-3.5 pb-1.5">
          <ReadingAnimation progress={progress} done={finished} counter={counter} />
        </div>
        <div className="flex items-baseline justify-between gap-3 text-[0.9375rem]">
          {/* Only the stage is announced; the percentage changes too often to be read out. */}
          <span aria-live="polite" className="font-semibold">
            {finished ? "Book processed" : stageLabel(job)}
          </span>
          <span className="font-bold tabular-nums">{progress}%</span>
        </div>
        <Progress value={progress} aria-label="Processing progress" className="bg-surface h-2" />
        <p className="text-muted-foreground text-sm">
          {finished
            ? "Every chapter has its notes. You can now generate a summary and ask questions."
            : "The summary, contents and questions open when processing is done."}
        </p>
      </section>
    );
  }

  if (book.status === "failed") {
    return (
      <Alert variant="destructive">
        <AlertTitle>Processing failed</AlertTitle>
        <AlertDescription>
          {book.error_message ?? "The book could not be processed."}
        </AlertDescription>
        {/* Demo books are read-only: only the owner can start processing again. */}
        {!book.is_demo && (
          <Button
            variant="outline"
            className="text-foreground mt-2 h-9 w-fit px-3.5 font-semibold"
            disabled={retrying}
            onClick={onRetry}
          >
            {retrying ? "Retrying…" : "Retry"}
          </Button>
        )}
      </Alert>
    );
  }

  return null;
}
