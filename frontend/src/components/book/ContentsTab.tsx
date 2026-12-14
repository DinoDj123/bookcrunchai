"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { Skeleton } from "@/components/ui/skeleton";
import { errorMessage } from "@/lib/api";
import { type Chapter, listChapters } from "@/lib/books";
import { chapterAnchor, useChapterAnchor } from "@/lib/chapter-anchor";
import { cn } from "@/lib/utils";

const KIND_LABEL: Record<string, string> = {
  front_matter: "Front matter",
  back_matter: "Back matter",
};

type Props = {
  bookId: string;
  /** False when the parser found no chapters and cut the book into parts instead (FR-005). */
  chaptersDetected: boolean;
};

/** The table of contents (FR-005). Every entry opens its chapter in the reader. Every chapter has
 *  the id `chapter-<position>`, so /books/<id>#chapter-3 leads to the third entry: the reader's
 *  back link returns there (see lib/chapter-anchor.ts). */
export function ContentsTab({ bookId, chaptersDetected }: Props) {
  const [chapters, setChapters] = useState<Chapter[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const anchor = useChapterAnchor();

  useEffect(() => {
    let ignore = false;
    listChapters(bookId)
      .then((answer) => {
        if (!ignore) setChapters(answer.chapters);
      })
      .catch((caught) => {
        if (!ignore) setError(errorMessage(caught));
      });
    return () => {
      ignore = true;
    };
  }, [bookId]);

  // The browser cannot scroll to an anchor that is not in the page yet, so it is done here once
  // the chapters have arrived, and again when the anchor changes.
  useEffect(() => {
    if (chapters && anchor) {
      document.getElementById(anchor)?.scrollIntoView({ block: "center" });
    }
  }, [chapters, anchor]);

  if (error) {
    return (
      <Alert variant="destructive">
        <AlertDescription>{error}</AlertDescription>
      </Alert>
    );
  }
  if (!chapters) {
    return (
      <div className="panel p-5">
        <Skeleton className="h-40 w-full" />
      </div>
    );
  }
  if (chapters.length === 0) {
    return (
      <p className="panel text-muted-foreground p-5 text-base">
        The chapters appear here once the book has been processed.
      </p>
    );
  }

  return (
    <div className="flex flex-col gap-3">
      {/* Without it "Part 1", "Part 2" look like the book's own division, and the summary and the
          key ideas are built on these parts. */}
      {!chaptersDetected && (
        <p className="text-muted-foreground text-sm">
          Chapters were not detected in this book. It is divided into parts of about 5,000 words
          instead.
        </p>
      )}
      <ol className="panel divide-y overflow-hidden">
        {chapters.map((chapter) => {
          const id = chapterAnchor(chapter.position);
          return (
            <li
              key={chapter.position}
              id={id}
              aria-current={anchor === id ? "location" : undefined}
              className={cn(
                "flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 px-4 py-3 sm:px-5",
                anchor === id && "bg-accent-softer",
              )}
            >
              <Link
                href={`/books/${bookId}/chapters/${chapter.position}`}
                className="min-w-0 text-base break-words hover:underline hover:underline-offset-4"
              >
                <span className="text-muted-foreground mr-2 tabular-nums">{chapter.position}.</span>
                <span className="text-primary">{chapter.title}</span>
              </Link>
              <span className="text-muted-foreground text-sm">
                {KIND_LABEL[chapter.kind] && `${KIND_LABEL[chapter.kind]} · `}
                {chapter.word_count.toLocaleString("en")} words
              </span>
            </li>
          );
        })}
      </ol>
    </div>
  );
}
