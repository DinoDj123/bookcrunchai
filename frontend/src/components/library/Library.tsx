"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { BookCover } from "@/components/book/BookCover";
import { StatusBadge } from "@/components/book/StatusBadge";
import { UploadDropzone } from "@/components/library/UploadDropzone";
import { BookMark } from "@/components/Logo";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Skeleton } from "@/components/ui/skeleton";
import { errorMessage } from "@/lib/api";
import { type BookListItem, getBook, isInProgress, listBooks, POLL_INTERVAL_MS } from "@/lib/books";
import { cn } from "@/lib/utils";

function BookCard({ book, progress }: { book: BookListItem; progress: number | null }) {
  const format = book.file_format.toUpperCase();
  return (
    <li className="min-w-0">
      <Link href={`/books/${book.id}`} className="group flex flex-col gap-3">
        <BookCover
          seed={book.id}
          title={book.title}
          author={book.author}
          status={book.status}
          progress={progress}
          className="transition-shadow group-hover:shadow-[0_10px_24px_-10px_rgb(43_53_80/0.35)]"
        />
        <span className="flex flex-col gap-1.5">
          <span className="line-clamp-3 font-serif text-[1.0625rem] leading-tight font-semibold wrap-anywhere">
            {book.title}
          </span>
          {/* The author is written on the cover, which screen readers skip. */}
          <span className="sr-only">by {book.author ?? "an unknown author"}</span>
          <span className="text-muted-foreground flex flex-wrap items-center gap-x-2 gap-y-1 text-[0.8125rem]">
            <StatusBadge status={book.status} progress={progress} />
            <span>
              {format}
              {book.status === "failed"
                ? " · open to retry"
                : book.word_count !== null && ` · ${book.word_count.toLocaleString("en")} words`}
            </span>
          </span>
        </span>
      </Link>
    </li>
  );
}

const GRID = "grid grid-cols-2 gap-x-4 gap-y-6 sm:grid-cols-3 sm:gap-7 lg:grid-cols-5";

/** The books of a list, or `empty` when there are none: a card with the mark and `emptyHint`
 *  below it when a hint is given, otherwise a dashed box. */
function BookGrid({
  books,
  progress,
  empty,
  emptyHint,
}: {
  books: BookListItem[];
  progress: Progress;
  empty: string;
  emptyHint?: string;
}) {
  if (books.length === 0 && emptyHint) {
    return (
      <div className="panel relative isolate flex items-center gap-3.5 overflow-hidden p-4.5">
        <BookMark
          strokeWidth={0.9}
          className="text-accent-soft absolute -right-5.5 -bottom-6.5 -z-10 size-25 -rotate-10"
        />
        <span
          aria-hidden="true"
          className="bg-accent-soft text-primary flex size-12 shrink-0 items-center justify-center rounded-lg"
        >
          <BookMark className="size-5.5" />
        </span>
        <div className="flex min-w-0 flex-col gap-1 pr-14">
          <p className="font-medium">{empty}</p>
          <p className="text-muted-foreground text-sm">{emptyHint}</p>
        </div>
      </div>
    );
  }
  if (books.length === 0) {
    return (
      <p className="text-muted-foreground rounded-lg border border-dashed px-4 py-6 text-center">
        {empty}
      </p>
    );
  }
  return (
    <ul className={GRID}>
      {books.map((book) => (
        <BookCard key={book.id} book={book} progress={progress[book.id] ?? null} />
      ))}
    </ul>
  );
}

/** Three covers' worth of grey while the list is read. */
function GridSkeleton() {
  return (
    <div className={GRID} aria-busy="true" aria-label="Loading the books">
      {[0, 1, 2].map((index) => (
        <Skeleton key={index} className="bg-border/60 aspect-[2/3] w-full rounded-md" />
      ))}
    </div>
  );
}

/** "3 books", next to the heading of a list. */
function Count({ books, className }: { books: BookListItem[]; className?: string }) {
  return (
    <span
      className={cn(
        "flex h-[1.375rem] items-center rounded-full px-2 text-xs font-bold whitespace-nowrap",
        className,
      )}
    >
      {books.length} {books.length === 1 ? "book" : "books"}
    </span>
  );
}

/** The percentage of the running job, by book id. */
type Progress = Record<string, number>;

/**
 * GET /books names the status of a book but not how far its job is, so for the books that are
 * being processed (usually one) the book itself is read too. A book whose answer fails is shown
 * without a percentage.
 */
async function readProgress(books: BookListItem[]): Promise<Progress> {
  const inProgress = books.filter((book) => isInProgress(book.status));
  const entries = await Promise.all(
    inProgress.map(async (book) => {
      try {
        const { active_job: job } = await getBook(book.id);
        return job ? ([book.id, job.progress] as const) : null;
      } catch {
        return null;
      }
    }),
  );
  return Object.fromEntries(entries.filter((entry) => entry !== null));
}

/** The library (section 8.1, FR-015): the user's own books with the upload area, and the demo
 *  books. The API sends one list; `is_demo` tells the two apart. */
export function Library() {
  const router = useRouter();
  const [books, setBooks] = useState<BookListItem[] | null>(null);
  const [progress, setProgress] = useState<Progress>({});
  const [error, setError] = useState<string | null>(null);

  // While a book is being processed the list is read again, so its status does not go stale.
  const refreshing = books?.some((book) => isInProgress(book.status)) ?? false;

  useEffect(() => {
    let ignore = false;
    const load = () =>
      listBooks()
        .then(async (answer) => {
          const percentages = await readProgress(answer.books);
          if (ignore) return;
          setBooks(answer.books);
          setProgress(percentages);
          setError(null);
        })
        .catch((caught) => {
          if (!ignore) setError(errorMessage(caught));
        });

    void load();
    const timer = refreshing ? setInterval(load, POLL_INTERVAL_MS) : undefined;
    return () => {
      ignore = true;
      clearInterval(timer);
    };
  }, [refreshing]);

  const myBooks = books?.filter((book) => !book.is_demo);
  const demoBooks = books?.filter((book) => book.is_demo);

  return (
    <div className="flex flex-col">
      <h1 className="sr-only">Library</h1>

      {/* The upload area is the main part of the page: a new visitor starts here. */}
      <UploadDropzone onUploaded={(bookId) => router.push(`/books/${bookId}`)} />

      {/* A failed refresh keeps the list that is already shown. */}
      {error && !books && (
        <Alert variant="destructive" className="mt-6">
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}

      <section aria-labelledby="my-books" className="mt-10 flex flex-col gap-5 sm:mt-14">
        <div className="flex items-center gap-2.5">
          <h2 id="my-books" className="font-serif text-[1.625rem] font-semibold -tracking-[0.01em]">
            My books
          </h2>
          {myBooks && myBooks.length > 0 && (
            <Count books={myBooks} className="bg-surface text-muted-foreground border" />
          )}
        </div>
        {myBooks ? (
          <BookGrid
            books={myBooks}
            progress={progress}
            empty="You have not uploaded a book yet."
            emptyHint="Your uploaded books will appear here."
          />
        ) : (
          !error && <GridSkeleton />
        )}
      </section>

      <section
        aria-labelledby="demo-library"
        className="mt-10 flex flex-col gap-5 border-t pt-8 sm:mt-13"
      >
        <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
          <div className="flex items-center gap-2.5">
            <h2 id="demo-library" className="font-serif text-2xl font-semibold -tracking-[0.01em]">
              Demo library
            </h2>
            {demoBooks && demoBooks.length > 0 && (
              <Count books={demoBooks} className="bg-accent-soft text-primary" />
            )}
          </div>
          <p className="text-muted-foreground text-[0.8125rem] sm:text-sm">
            Already processed — open one to try the summary and questions
          </p>
        </div>
        {demoBooks ? (
          <BookGrid books={demoBooks} progress={progress} empty="There are no demo books yet." />
        ) : (
          !error && <GridSkeleton />
        )}
      </section>
    </div>
  );
}
