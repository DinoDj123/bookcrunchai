"use client";

import { PlusIcon } from "lucide-react";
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
        {/* Under the mouse (and with keyboard focus) the cover opens around its left edge and shows
            a page. The perspective is seen from the bottom edge, so that edge stays where it is
            and the cover never reaches over the title; it narrows to the left, so nothing leaves
            the column. With reduced motion only the shadow and the blue title remain. */}
        <span className="relative block [perspective-origin:50%_100%] [perspective:3000px]">
          {/* The page under the cover; seen only while the cover is open. */}
          <span
            aria-hidden="true"
            className="bg-background absolute inset-0 flex flex-col gap-2 rounded-md border py-6 pr-3.5 pl-[74%]"
          >
            <span className="bg-border h-1 rounded-full" />
            <span className="bg-border h-1 rounded-full" />
            <span className="h-1 rounded-full bg-[#f5b83d]" />
            <span className="bg-border h-1 rounded-full" />
            <span className="bg-border h-1 w-3/5 rounded-full" />
          </span>
          <BookCover
            seed={book.id}
            title={book.title}
            author={book.author}
            status={book.status}
            progress={progress}
            className="origin-left group-hover:shadow-[10px_-4px_20px_-14px_rgb(43_53_80/0.55)] motion-safe:transition-[transform,box-shadow] motion-safe:duration-300 motion-safe:group-hover:[transform:scaleX(0.8)_rotateY(-34deg)] motion-safe:group-focus-visible:[transform:scaleX(0.8)_rotateY(-34deg)]"
          />
        </span>
        <span className="flex flex-col gap-1.5">
          <span className="group-hover:text-primary line-clamp-3 font-serif text-[1.0625rem] leading-tight font-semibold wrap-anywhere">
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

/** The empty "My books": a compact card on a phone, a band with a second upload button from
 *  640 px. "You have not uploaded a book yet." is found by the end-to-end test. */
function EmptyMyBooks() {
  return (
    <div className="panel relative isolate flex items-center gap-3.5 overflow-hidden p-4.5 sm:gap-7 sm:px-7 sm:py-6">
      {/* Phone: the mark in a tile and a pale outline in the corner. */}
      <BookMark
        strokeWidth={0.9}
        className="text-accent-soft absolute -right-5.5 -bottom-6.5 -z-10 size-25 -rotate-10 sm:hidden"
      />
      <span
        aria-hidden="true"
        className="bg-accent-soft text-primary flex size-12 shrink-0 items-center justify-center rounded-lg sm:hidden"
      >
        <BookMark className="size-5.5" />
      </span>
      {/* From 640 px: three small covers. */}
      <span aria-hidden="true" className="relative hidden h-24 w-31 shrink-0 sm:block">
        <span className="bg-accent-soft border-background absolute top-3 left-0 h-19.5 w-13 -rotate-10 rounded border-[1.5px]" />
        <span className="bg-foreground border-background absolute top-1.5 left-9 h-19.5 w-13 rounded border-[1.5px]" />
        <span className="bg-primary border-background absolute top-3 left-18 h-19.5 w-13 rotate-10 rounded border-[1.5px]" />
      </span>
      <div className="flex min-w-0 flex-1 flex-col gap-1 pr-14 sm:pr-0">
        <p className="font-medium sm:font-serif sm:text-xl sm:font-semibold">
          You have not uploaded a book yet.
        </p>
        <p className="text-muted-foreground text-sm sm:text-[0.9375rem]">
          Your uploaded books will appear here.
        </p>
      </div>
      {/* Opens the file input of the upload area above: the same upload, not a second one. */}
      <button
        type="button"
        onClick={() => document.getElementById("book-file")?.click()}
        className="border-primary text-primary bg-background hover:bg-accent-softer focus-visible:ring-ring/50 hidden h-11 shrink-0 items-center gap-2.5 rounded-lg border px-5 text-[0.9375rem] font-semibold outline-none focus-visible:ring-3 sm:inline-flex"
      >
        <PlusIcon aria-hidden="true" className="size-4.5" strokeWidth={2.2} />
        Choose a file
      </button>
    </div>
  );
}

function BookGrid({
  books,
  progress,
  empty,
}: {
  books: BookListItem[];
  progress: Progress;
  empty: string;
}) {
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
          myBooks.length === 0 ? (
            <EmptyMyBooks />
          ) : (
            <BookGrid
              books={myBooks}
              progress={progress}
              empty="You have not uploaded a book yet."
            />
          )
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
