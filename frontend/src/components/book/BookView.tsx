"use client";

import {
  CircleDollarSignIcon,
  ListIcon,
  type LucideIcon,
  MessageCircleIcon,
  TextIcon,
} from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { toast } from "sonner";

import { AskTab } from "@/components/ask/AskTab";
import { BookCover } from "@/components/book/BookCover";
import { ContentsTab } from "@/components/book/ContentsTab";
import { CostTab } from "@/components/book/CostTab";
import { DeleteBook } from "@/components/book/DeleteBook";
import { ProcessingStatus } from "@/components/book/ProcessingStatus";
import { StatusBadge } from "@/components/book/StatusBadge";
import { SummaryTab } from "@/components/summary/SummaryTab";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { ApiError, errorMessage } from "@/lib/api";
import {
  type ActiveJob,
  type Book,
  getBook,
  getJob,
  isInProgress,
  POLL_INTERVAL_MS,
  retryBook,
} from "@/lib/books";
import { currentChapterAnchor } from "@/lib/chapter-anchor";
import { currentQuestionAnchor } from "@/lib/question-anchor";
import { cn } from "@/lib/utils";

/** The tab the page address asks for: a chapter anchor (#chapter-3) opens the Contents tab, an
 *  answer's anchor (#question-<id>, from the chapter reader) the Ask tab; null for any other. */
function tabInAddress(): string | null {
  if (currentChapterAnchor()) return "contents";
  if (currentQuestionAnchor()) return "ask";
  return null;
}

export function BookSkeleton() {
  return (
    <div className="panel flex flex-col gap-4 p-6" aria-busy="true" aria-label="Loading the book">
      <Skeleton className="h-8 w-2/3" />
      <Skeleton className="h-5 w-1/3" />
      <Skeleton className="h-40 w-full" />
    </div>
  );
}

/** A fact about the book in the row under its title: the format, the number of words. */
function Fact({ className, children }: { className?: string; children: React.ReactNode }) {
  return (
    <span
      className={cn(
        "bg-surface text-muted-foreground flex h-[1.625rem] items-center rounded-full px-2.5 whitespace-nowrap",
        className,
      )}
    >
      {children}
    </span>
  );
}

/** One of the underlined tabs: an icon from 640 px, the name, and a line in the accent colour
 *  under the open one. The line is drawn on the bottom edge of the row of tabs. */
function BookTab({
  value,
  icon: Icon,
  disabled,
  children,
}: {
  value: string;
  icon: LucideIcon;
  disabled?: boolean;
  children: React.ReactNode;
}) {
  return (
    <TabsTrigger
      value={value}
      disabled={disabled}
      className="text-muted-foreground after:bg-primary data-active:text-foreground h-[2.625rem] flex-none gap-2 px-2.5 font-semibold group-data-horizontal/tabs:after:bottom-0 sm:px-3.5"
    >
      <Icon aria-hidden="true" className="in-data-[state=active]:text-primary max-sm:hidden" />
      {children}
    </TabsTrigger>
  );
}

/** The book page (section 8.1): what the book is, what is happening to it, and its tabs. */
export function BookView() {
  const { id } = useParams<{ id: string }>();
  const [book, setBook] = useState<Book | null>(null);
  // The job being polled. It starts as the book's active_job and is then replaced by every
  // answer of GET /jobs/{id}.
  const [job, setJob] = useState<ActiveJob | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [retrying, setRetrying] = useState(false);
  // An address with an anchor opens on its tab (tabInAddress). On the server there is no address
  // to read; that is harmless, because the tabs are rendered only after the book has been loaded
  // in the browser.
  const [tab, setTab] = useState(() =>
    typeof window === "undefined" ? "summary" : (tabInAddress() ?? "summary"),
  );

  useEffect(() => {
    let ignore = false;
    getBook(id)
      .then((loaded) => {
        if (ignore) return;
        setBook(loaded);
        setJob(loaded.active_job);
      })
      .catch((caught) => {
        if (!ignore) setError(errorMessage(caught));
      });
    return () => {
      ignore = true;
    };
  }, [id]);

  // Polling (FR-012). While the book is being processed, its job is asked for the stage and
  // progress every 2.5 s. When the job is no longer queued or running, the book is read again:
  // it is then ready, or failed with the message to show. The effect ends itself, because a
  // book that is ready or failed is not "in progress".
  const inProgress = book !== null && isInProgress(book.status);
  const jobId = job?.id ?? null;
  useEffect(() => {
    if (!inProgress) return;
    let ignore = false;

    async function poll() {
      try {
        if (jobId) {
          const current = await getJob(jobId);
          if (ignore) return;
          setJob(current);
          if (current.status === "queued" || current.status === "running") return;
        }
        const loaded = await getBook(id);
        if (ignore) return;
        setBook(loaded);
        setJob(loaded.active_job);
      } catch (caught) {
        // A lost connection or a busy server: the next round asks again. A book that no
        // longer exists will not come back.
        if (!ignore && caught instanceof ApiError && caught.status === 404) {
          setBook(null);
          setError(errorMessage(caught));
        }
      }
    }

    const timer = setInterval(poll, POLL_INTERVAL_MS);
    return () => {
      ignore = true;
      clearInterval(timer);
    };
  }, [id, inProgress, jobId]);

  // A link to a chapter or an answer clicked anywhere on the page switches to its tab.
  useEffect(() => {
    const openTab = () => {
      const inAddress = tabInAddress();
      if (inAddress) setTab(inAddress);
    };
    window.addEventListener("hashchange", openTab);
    return () => window.removeEventListener("hashchange", openTab);
  }, []);

  async function retry() {
    setRetrying(true);
    try {
      try {
        await retryBook(id);
      } catch (caught) {
        // 409: the book is not failed any more (a retry from another tab, for example).
        // Reading it again below shows what it really is.
        if (!(caught instanceof ApiError && caught.code === "BOOK_NOT_FAILED")) throw caught;
      }
      const loaded = await getBook(id);
      setBook(loaded);
      setJob(loaded.active_job);
    } catch (caught) {
      toast.error(errorMessage(caught), {
        action: { label: "Retry", onClick: () => void retry() },
      });
    } finally {
      setRetrying(false);
    }
  }

  if (!book) {
    if (!error) return <BookSkeleton />;
    return (
      <div className="panel flex flex-col items-start gap-4 p-5 sm:p-6">
        <h1 className="font-serif text-2xl font-semibold">The book could not be opened</h1>
        <Alert variant="destructive">
          <AlertDescription>{error}</AlertDescription>
        </Alert>
        <Link href="/" className="text-primary text-sm hover:underline hover:underline-offset-4">
          ← Library
        </Link>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-5">
      <Link
        href="/"
        className="text-primary w-fit text-sm hover:underline hover:underline-offset-4"
      >
        ← Library
      </Link>

      <header className="panel flex flex-wrap items-center gap-4 p-4 sm:gap-6 sm:p-6">
        <BookCover
          size="small"
          seed={book.id}
          title={book.title}
          author={book.author}
          status={book.status}
        />
        <div className="min-w-0 flex-[1_1_20rem]">
          <h1 className="font-serif text-2xl leading-tight font-semibold -tracking-[0.02em] wrap-anywhere sm:text-[2rem]">
            {book.title}
          </h1>
          <p className="text-muted-foreground mt-1 mb-3 text-base break-words">
            {book.author ?? "Unknown author"}
          </p>
          <p className="flex flex-wrap gap-2 text-[0.8125rem]">
            <StatusBadge status={book.status} className="h-[1.625rem]" />
            <Fact className="uppercase">{book.file_format}</Fact>
            {book.word_count !== null && <Fact>{book.word_count.toLocaleString("en")} words</Fact>}
            {book.chapter_count > 0 && <Fact>{book.chapter_count} chapters</Fact>}
            {book.is_demo && (
              <Fact className="bg-accent-soft text-primary font-semibold">Demo book</Fact>
            )}
          </p>
        </div>
        {/* Demo books are read-only for everyone (FR-015). */}
        {!book.is_demo && (
          <DeleteBook bookId={book.id} title={book.title} busy={job?.status === "running"} />
        )}
      </header>

      {/* The key gives every book its own status: what it remembers of one book's processing
          (the chapter count, that it has just finished) must not be shown for another. */}
      <ProcessingStatus key={book.id} book={book} job={job} retrying={retrying} onRetry={retry} />

      {/* While the book is processed there is nothing behind the other tabs yet: they are
          switched off, and the Summary tab says what is being waited for. */}
      <Tabs value={inProgress ? "summary" : tab} onValueChange={setTab} className="gap-5">
        {/* On a narrow screen the row scrolls sideways if the four tabs do not fit. */}
        <TabsList
          variant="line"
          className="h-auto! w-full justify-start gap-1 overflow-x-auto p-0 shadow-[inset_0_-1px_0_var(--border)]"
        >
          <BookTab value="summary" icon={TextIcon}>
            Summary
          </BookTab>
          <BookTab value="contents" icon={ListIcon} disabled={inProgress}>
            Contents
          </BookTab>
          <BookTab value="cost" icon={CircleDollarSignIcon} disabled={inProgress}>
            Cost
          </BookTab>
          <BookTab value="ask" icon={MessageCircleIcon} disabled={inProgress}>
            Ask
          </BookTab>
        </TabsList>
        <TabsContent value="summary">
          <SummaryTab
            bookId={book.id}
            bookReady={book.status === "ready"}
            processing={inProgress}
            onAsk={() => setTab("ask")}
          />
        </TabsContent>
        <TabsContent value="contents">
          <ContentsTab bookId={book.id} chaptersDetected={book.chapters_detected} />
        </TabsContent>
        <TabsContent value="cost">
          <CostTab bookId={book.id} />
        </TabsContent>
        {/* Kept mounted while another tab is open, so an answer that is being written is not
            lost when the user looks at the summary in the meantime. */}
        <TabsContent value="ask" forceMount className="data-[state=inactive]:hidden">
          <AskTab bookId={book.id} bookStatus={book.status} />
        </TabsContent>
      </Tabs>
    </div>
  );
}
