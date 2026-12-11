"use client";

import { ClockIcon } from "lucide-react";
import { useEffect, useState } from "react";

import { CrunchAnimation } from "@/components/summary/CrunchAnimation";
import { OptionGroup } from "@/components/summary/OptionGroup";
import { SummaryBody, SummarySide, summaryStats } from "@/components/summary/SummaryView";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError, errorMessage } from "@/lib/api";
import { type ActiveJob, getJob, POLL_INTERVAL_MS } from "@/lib/books";
import {
  findSummary,
  isQueued,
  requestSummary,
  type Summary,
  type SummaryLanguage,
  type SummaryLength,
} from "@/lib/summaries";
import { cn } from "@/lib/utils";

const LENGTHS = [
  { value: "5min", label: "5 minutes" },
  { value: "15min", label: "15 minutes" },
] as const;

const LANGUAGES = [
  { value: "en", label: "English" },
  { value: "cnr", label: "Montenegrin" },
] as const;

const GENERATION_FAILED = "The summary could not be generated.";

type Choice = { bookId: string; length: SummaryLength; language: SummaryLanguage };

type View =
  | { kind: "loading" }
  // No summary is stored for this choice; the user decides whether to generate one.
  | { kind: "none" }
  // jobId is null until the API has answered with the job; job is null until its first poll.
  | { kind: "generating"; jobId: string | null; job: ActiveJob | null }
  | { kind: "ready"; summary: Summary }
  // "again" is what the Try again button repeats: reading the stored summary, or generating.
  | { kind: "failed"; title: string; message: string; again: "load" | "generate" };

function loadFailed(error: unknown): View {
  return {
    kind: "failed",
    title: "The summary could not be loaded",
    message: errorMessage(error),
    again: "load",
  };
}

function generationFailed(message: string): View {
  return { kind: "failed", title: "The summary was not generated", message, again: "generate" };
}

/** What the summary job is doing, in words for the user. The API names its only stage "reduce"
 *  and reports 0 % until it is done: the summary is one LLM call, with nothing to measure on the
 *  way. So the tab shows neither: the state in words, and a bar that moves without claiming a
 *  percentage. A bar that stays at 0 % for minutes looks stuck, and the name of a pipeline step
 *  tells the user nothing. */
function jobLabel(job: ActiveJob | null): string {
  return job?.status === "running" ? "Writing the summary" : "Waiting in the queue";
}

/** Get or generate (POST): the stored summary, or the job that is generating it. */
async function requestedView({ bookId, length, language }: Choice): Promise<View> {
  const answer = await requestSummary(bookId, length, language);
  if (isQueued(answer)) return { kind: "generating", jobId: answer.job.id, job: null };
  return { kind: "ready", summary: answer };
}

/** What is stored for this choice, without starting a generation nobody asked for. */
async function storedView(choice: Choice): Promise<View> {
  const found = await findSummary(choice.bookId, choice.length, choice.language);
  if (found === null) return { kind: "none" };
  if (found.status === "ready") return { kind: "ready", summary: found };
  if (found.status === "failed") {
    return generationFailed(found.job?.error_message ?? GENERATION_FAILED);
  }
  // Queued or running: it was started earlier (the page was reloaded, or in another tab).
  // Asking for it again starts nothing new and answers with the job to follow. POST is used
  // instead of the job in the GET answer because it also hands a job that is still waiting to
  // the queue again, should the first attempt to queue it have been lost.
  return requestedView(choice);
}

/** One length and language of a book's summary: looks for a stored one, offers to generate it
 *  if there is none, follows the job while it is generated, and then shows it (UC-002).
 *  The parent gives it a key made of the choice, so a new choice starts from a clean state.
 *
 *  It draws the part of the card under the bar with the choices. The parent draws what stands
 *  around the text of a ready summary (the word count in the bar, the key ideas beside the
 *  card), so it is told through `onSummary` which summary is on screen, or null for none. */
function SummaryFor({
  bookId,
  length,
  language,
  onSummary,
}: Choice & { onSummary: (summary: Summary | null) => void }) {
  const [view, setView] = useState<View>({ kind: "loading" });
  // Raised by "Try again" after a failed read, to read again.
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let ignore = false;
    storedView({ bookId, length, language })
      .then((loaded) => {
        if (!ignore) setView(loaded);
      })
      .catch((caught) => {
        if (!ignore) setView(loadFailed(caught));
      });
    return () => {
      ignore = true;
    };
  }, [bookId, length, language, attempt]);

  // Polling, as for the book's own job (FR-012): at once, then every 2.5 s until the job is no
  // longer queued or running. The first poll does not wait, so a job that is already running
  // (the page was reloaded) is not shown as waiting in the queue. The effect ends itself, because
  // every other view has no job to follow.
  const jobId = view.kind === "generating" ? view.jobId : null;
  useEffect(() => {
    if (!jobId) return;
    let ignore = false;

    const poll = async () => {
      try {
        const job = await getJob(jobId);
        if (ignore) return;
        if (job.status === "queued" || job.status === "running") {
          setView({ kind: "generating", jobId, job });
          return;
        }
        if (job.status === "failed") {
          setView(generationFailed(job.error_message ?? GENERATION_FAILED));
          return;
        }
        const found = await findSummary(bookId, length, language);
        if (ignore) return;
        setView(
          found?.status === "ready"
            ? { kind: "ready", summary: found }
            : generationFailed(GENERATION_FAILED),
        );
      } catch (caught) {
        // A lost connection or a busy server: the next round asks again. A job that no longer
        // exists will not come back.
        if (!ignore && caught instanceof ApiError && caught.status === 404) {
          setView(loadFailed(caught));
        }
      }
    };

    void poll();
    const timer = setInterval(poll, POLL_INTERVAL_MS);
    return () => {
      ignore = true;
      clearInterval(timer);
    };
  }, [bookId, length, language, jobId]);

  const ready = view.kind === "ready" ? view.summary : null;
  useEffect(() => onSummary(ready), [ready, onSummary]);

  function generate() {
    setView({ kind: "generating", jobId: null, job: null });
    requestedView({ bookId, length, language })
      .then(setView)
      .catch((caught) => setView(generationFailed(errorMessage(caught))));
  }

  function tryAgain(again: "load" | "generate") {
    if (again === "generate") {
      generate();
    } else {
      setView({ kind: "loading" });
      setAttempt((count) => count + 1);
    }
  }

  switch (view.kind) {
    case "loading":
      return (
        <div className="p-4 sm:p-6">
          <Skeleton className="h-40 w-full" aria-label="Loading the summary" />
        </div>
      );

    case "none":
      return (
        <div className="flex flex-col items-center gap-4 px-4 py-10 text-center sm:py-12">
          <p className="font-serif text-[1.1875rem]">
            This book has no {length === "5min" ? "5-minute" : "15-minute"} summary in{" "}
            {language === "en" ? "English" : "Montenegrin"} yet.
          </p>
          <Button className="h-[2.625rem] px-5 text-[0.9375rem] font-semibold" onClick={generate}>
            Generate summary
          </Button>
        </div>
      );

    case "generating":
      return (
        <section
          aria-labelledby="summary-generating"
          className="mx-auto flex w-full max-w-[43.5rem] flex-col gap-3.5 px-4 py-6 text-center sm:px-8 sm:py-8"
        >
          <h2 id="summary-generating" className="font-serif text-[1.3125rem] font-semibold">
            Generating the summary
          </h2>
          {/* Without a percentage (see jobLabel): the book keeps its size and the lines of the
              summary are written in a loop. The picture has its own plate in the surface colour;
              the picture itself is unchanged. */}
          <div className="bg-surface rounded-lg py-3">
            <CrunchAnimation />
          </div>
          <p className="text-[0.9375rem] font-semibold" aria-live="polite">
            {jobLabel(view.job)}
          </p>
          {/* A progress bar without a value is "busy, amount unknown" to a screen reader too.
              For users who asked for less motion it is a still, pale bar. */}
          <div
            role="progressbar"
            aria-label="Generating the summary"
            className="bg-surface relative h-2 w-full overflow-hidden rounded-full"
          >
            <div className="bg-primary motion-safe:animate-indeterminate absolute inset-y-0 left-0 w-1/3 rounded-full motion-reduce:w-full motion-reduce:opacity-30" />
          </div>
          <p className="text-muted-foreground text-sm">
            This can take a few minutes. You can leave this page. The summary is saved when it is
            finished.
          </p>
        </section>
      );

    case "failed":
      return (
        <div className="p-4 sm:p-6">
          <Alert variant="destructive">
            <AlertTitle>{view.title}</AlertTitle>
            <AlertDescription>{view.message}</AlertDescription>
            <Button
              variant="outline"
              className="text-foreground mt-2 h-9 w-fit px-3.5 font-semibold"
              onClick={() => tryAgain(view.again)}
            >
              Try again
            </Button>
          </Alert>
        </div>
      );

    case "ready":
      return <SummaryBody summary={view.summary} />;
  }
}

type Props = {
  bookId: string;
  /** Summaries are built from the chapter notes, so only a processed book can have one. */
  bookReady: boolean;
  /** The book is being processed: the place of the summary is drawn while it is waited for. */
  processing?: boolean;
  /** Opens the Ask tab, from the invitation next to a summary. */
  onAsk: () => void;
};

/** The Summary tab of the book page (section 8.1, UC-002): the choice of length and language,
 *  and the summary for that choice. */
export function SummaryTab({ bookId, bookReady, processing = false, onAsk }: Props) {
  const [length, setLength] = useState<SummaryLength>("5min");
  const [language, setLanguage] = useState<SummaryLanguage>("en");
  // The ready summary on screen, as SummaryFor reports it; null while there is none.
  const [summary, setSummary] = useState<Summary | null>(null);
  // For a moment after a new choice the report is still the one of the choice before.
  const shown = summary?.length === length && summary.language === language ? summary : null;

  if (!bookReady) {
    return (
      <div className="flex flex-col gap-3.5">
        {processing && (
          <div aria-hidden="true" className="panel flex flex-col gap-3 p-5 sm:p-7">
            <div className="bg-surface h-4 w-[22%] rounded" />
            <div className="bg-surface h-3 w-[92%] rounded" />
            <div className="bg-surface h-3 w-[64%] rounded" />
          </div>
        )}
        <p className="text-muted-foreground text-center text-sm">
          A summary can be generated once the book has been processed.
        </p>
      </div>
    );
  }

  return (
    // Two columns only when there is something for the second: without a ready summary the
    // card takes the whole width.
    <div
      className={cn("grid gap-5", shown && "lg:grid-cols-[minmax(0,1fr)_18.75rem] lg:items-start")}
    >
      <div className="panel min-w-0">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-3 border-b px-4 py-3.5 sm:px-5">
          <OptionGroup legend="Length" options={LENGTHS} value={length} onChange={setLength} />
          <OptionGroup
            legend="Language"
            variant="chips"
            options={LANGUAGES}
            value={language}
            onChange={setLanguage}
          />
          {shown && (
            <p className="text-muted-foreground flex items-center gap-1.5 text-[0.8125rem] max-sm:w-full sm:ml-auto">
              <ClockIcon aria-hidden="true" className="size-3.5" />
              {summaryStats(shown)}
            </p>
          )}
        </div>
        <SummaryFor
          key={`${length}/${language}`}
          bookId={bookId}
          length={length}
          language={language}
          onSummary={setSummary}
        />
      </div>
      {shown && <SummarySide bookId={bookId} summary={shown} onAsk={onAsk} />}
    </div>
  );
}
