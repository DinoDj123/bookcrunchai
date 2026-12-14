"use client";

import { type FormEvent, type KeyboardEvent, useEffect, useId, useRef, useState } from "react";
import { toast } from "sonner";

import { AnswerView } from "@/components/ask/AnswerView";
import { useUser } from "@/components/auth/AuthGate";
import { OptionGroup } from "@/components/summary/OptionGroup";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError, errorMessage } from "@/lib/api";
import type { BookStatus } from "@/lib/books";
import { OUTPUT_LANGUAGES, useOutputLanguage } from "@/lib/output-language";
import { currentQuestionAnchor, questionAnchor } from "@/lib/question-anchor";
import {
  type AnswerLanguage,
  type AskedQuestion,
  askQuestion,
  listQuestions,
  MAX_QUESTION_LENGTH,
  questionProblem,
} from "@/lib/questions";
import { cn } from "@/lib/utils";

type Request = { question: string; language: AnswerLanguage };

/** A question that failed. `retry`: asking again can help (the model was not reachable, the
 *  connection was lost). Such a failure is a toast with Try again (section 8.3); any other stays
 *  on screen next to the box, because it does not pass by itself (a 429 that says "in 30
 *  minutes", a book that is not ready, a request the model refuses). */
type Failure = { title: string; message: string; retry: boolean };

/** The error answers of POST /questions (specification 7.2) in words for the user. Nothing is
 *  stored when a question fails, so the question stays in the box. */
function failureFor(error: unknown): Failure {
  const code = error instanceof ApiError ? error.code : "";
  const failure = (title: string, message: string, retry: boolean) => ({ title, message, retry });
  switch (code) {
    case "BOOK_NOT_READY":
      // Also a ready book whose passages are not all indexed for search yet.
      return failure(
        "The book is not ready for questions",
        "Its passages are still being prepared for search. Try again in a few minutes.",
        false,
      );
    case "RATE_LIMITED":
      return failure("Too many questions", errorMessage(error), false);
    case "LLM_UNAVAILABLE":
      return failure(
        "The answer could not be written",
        "The language model cannot be reached at the moment. Try again.",
        true,
      );
    case "LLM_REQUEST_FAILED":
      return failure(
        "The answer could not be written",
        "The language model refused the request, so asking again will not help. The problem " +
          "is on our side, not in your question.",
        false,
      );
    case "VALIDATION_ERROR":
      return failure(
        "The question could not be sent",
        `A question must have between 1 and ${MAX_QUESTION_LENGTH} characters.`,
        false,
      );
    default:
      // A lost connection, a 500, or anything unexpected: worth one more try.
      return failure("The question could not be answered", errorMessage(error), true);
  }
}

/** Why the book cannot be asked about yet, or null if it can (UC-003: the book is ready). */
function notReadyText(status: BookStatus): string | null {
  switch (status) {
    case "ready":
      return null;
    case "failed":
      return "This book could not be processed, so it cannot be asked about. Retry the processing above.";
    default:
      return "Questions can be asked once the book has been processed. Its progress is shown above.";
  }
}

type Props = { bookId: string; bookStatus: BookStatus };

/**
 * The Ask tab of the book page (UC-003, FR-011): the question history of this book, oldest first,
 * and a box for a new question with the language of the answer. An answer takes up to about 15
 * seconds (section 4.1); until it arrives the question is shown as pending and cannot be sent
 * twice. A failed question stays in the box; the reason is a toast with Try again where asking
 * again can help, and a message next to the box where it cannot.
 */
export function AskTab({ bookId, bookStatus }: Props) {
  const [history, setHistory] = useState<AskedQuestion[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [question, setQuestion] = useState("");
  // One choice for the whole book page: the Summary tab shows and changes the same one.
  const [language, setLanguage] = useOutputLanguage();
  const [pending, setPending] = useState<Request | null>(null);
  const [failure, setFailure] = useState<Failure | null>(null);
  // The answer to bring into view: the newest one, or the one in the address (#question-<id>).
  const [focused, setFocused] = useState<string | null>(() =>
    typeof window === "undefined" ? null : currentQuestionAnchor(),
  );
  // The answer whose sources are shown, by its anchor: the one the user chose, the newest one,
  // or the one in the address. With none of these, the last answer that has sources.
  const [chosen, setChosen] = useState<string | null>(focused);
  const lastWithSources = history?.findLast((asked) => asked.answerable);
  const selected = chosen ?? (lastWithSources ? questionAnchor(lastWithSources.id) : null);
  const initial = useUser().email.charAt(0).toUpperCase();
  // A ref, not state: a double click sends two events before React renders the disabled button.
  const sending = useRef(false);
  const fieldId = useId();
  const hintId = useId();

  useEffect(() => {
    let ignore = false;
    listQuestions(bookId)
      .then((answer) => {
        if (!ignore) setHistory(answer.questions);
      })
      .catch((caught) => {
        if (!ignore) setLoadError(errorMessage(caught));
      });
    return () => {
      ignore = true;
    };
  }, [bookId, attempt]);

  // The browser cannot scroll to an answer that is not in the page yet, so it is done here once
  // the history has arrived, and again for every new answer.
  useEffect(() => {
    if (history && focused) {
      document.getElementById(focused)?.scrollIntoView({ block: "start", behavior: "smooth" });
    }
  }, [history, focused]);

  async function send(request: Request) {
    if (sending.current) return;
    sending.current = true;
    setPending(request);
    setFailure(null);
    try {
      const answer = await askQuestion(bookId, request.question, request.language);
      const asked: AskedQuestion = {
        ...answer,
        language: request.language,
        created_at: new Date().toISOString(),
      };
      setHistory((current) => [...(current ?? []), asked]);
      setQuestion("");
      setFocused(questionAnchor(answer.id));
      setChosen(questionAnchor(answer.id));
    } catch (caught) {
      const failed = failureFor(caught);
      if (failed.retry) {
        toast.error(failed.title, {
          description: failed.message,
          action: { label: "Try again", onClick: () => void send(request) },
        });
      } else {
        setFailure(failed);
      }
    } finally {
      sending.current = false;
      setPending(null);
    }
  }

  const problem = questionProblem(question);
  const length = question.trim().length;

  function submit(event: FormEvent) {
    event.preventDefault();
    if (problem === null) void send({ question: question.trim(), language });
  }

  // Enter sends, Shift+Enter starts a new line, as in most chat boxes.
  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      submit(event);
    }
  }

  const notReady = notReadyText(bookStatus);

  // Two columns from 1024 px: the questions and the box for a new one in the first, the sources
  // of the selected answer in the second (AnswerView). Everything else stays in the first.
  return (
    <div className="flex flex-col gap-4 lg:grid lg:grid-cols-[minmax(0,1fr)_22.5rem] lg:gap-x-5">
      {/* Shown next to the answers, not instead of them: a question asked after the history failed
          to load has its answer in `history`, and that answer must be seen. */}
      {loadError && (
        <Alert variant="destructive" className="lg:col-start-1">
          <AlertTitle>The earlier questions could not be loaded</AlertTitle>
          <AlertDescription>{loadError}</AlertDescription>
          <Button
            variant="outline"
            className="text-foreground mt-2 h-9 w-fit px-3.5 font-semibold"
            onClick={() => {
              setLoadError(null);
              setAttempt((count) => count + 1);
            }}
          >
            Try again
          </Button>
        </Alert>
      )}

      {history === null && !loadError && (
        <div className="panel p-5 lg:col-start-1">
          <Skeleton className="h-32 w-full" aria-label="Loading the earlier questions" />
        </div>
      )}

      {history !== null && history.length > 0 && (
        <section
          aria-label="Earlier questions"
          className="flex flex-col gap-4 lg:col-span-2 lg:grid lg:grid-cols-subgrid"
        >
          {history.map((asked) => (
            <AnswerView
              key={asked.id}
              bookId={bookId}
              answer={asked}
              language={asked.language}
              initial={initial}
              selected={selected === questionAnchor(asked.id)}
              onSelect={() => setChosen(questionAnchor(asked.id))}
              // Next.js keeps this page's state while the reader is open (React Activity) and
              // shows it again on Back, running the effects again: the scroll below then brings
              // this answer into view.
              onOpenCitation={() => {
                setFocused(questionAnchor(asked.id));
                setChosen(questionAnchor(asked.id));
              }}
            />
          ))}
        </section>
      )}

      {pending && (
        <section
          aria-label="Answering"
          aria-busy="true"
          className="panel p-4 sm:px-6 sm:py-5.5 lg:col-start-1"
        >
          <div className="mb-3.5 flex items-start gap-3">
            <span
              aria-hidden="true"
              className="bg-accent-soft text-primary flex size-7 shrink-0 items-center justify-center rounded-full text-xs font-bold"
            >
              {initial}
            </span>
            <p className="mt-px font-serif text-[1.1875rem] leading-snug font-semibold break-words whitespace-pre-line">
              {pending.question}
            </p>
          </div>
          <div className="flex flex-col gap-3 sm:ml-10">
            <p className="text-primary text-sm font-semibold" aria-live="polite">
              Finding the passages and writing the answer…
            </p>
            <div
              role="progressbar"
              aria-label="Writing the answer"
              className="bg-surface relative h-1 w-full overflow-hidden rounded-full"
            >
              <div className="bg-primary motion-safe:animate-indeterminate absolute inset-y-0 left-0 w-1/3 rounded-full motion-reduce:w-full motion-reduce:opacity-30" />
            </div>
            {/* The place of the answer, drawn while it is written. */}
            <div aria-hidden="true" className="flex flex-col gap-2.5 pt-1">
              <div className="bg-surface h-3 w-[94%] rounded" />
              <div className="bg-surface h-3 w-[82%] rounded" />
              <div className="bg-surface h-3 w-[58%] rounded" />
            </div>
            <p className="text-muted-foreground text-[0.8125rem]">
              This usually takes up to 15 seconds.
            </p>
          </div>
        </section>
      )}

      {failure && (
        <Alert variant="destructive" aria-live="assertive" className="lg:col-start-1">
          <AlertTitle>{failure.title}</AlertTitle>
          <AlertDescription>{failure.message}</AlertDescription>
        </Alert>
      )}

      {notReady ? (
        <p className="panel text-muted-foreground p-5 text-base lg:col-start-1">{notReady}</p>
      ) : (
        <form
          onSubmit={submit}
          className="panel flex flex-col gap-3 p-4 shadow-[0_8px_24px_-12px_rgb(43_53_80/0.2)] lg:col-start-1"
        >
          <label htmlFor={fieldId} className="text-sm font-bold">
            {history?.length ? "Ask another question" : "Ask a question about this book"}
          </label>
          <textarea
            id={fieldId}
            value={question}
            onChange={(event) => setQuestion(event.target.value)}
            onKeyDown={onKeyDown}
            rows={2}
            placeholder="What does the book say about…"
            aria-describedby={hintId}
            aria-invalid={length > MAX_QUESTION_LENGTH || undefined}
            className="border-input placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-ring/50 aria-invalid:border-destructive aria-invalid:ring-destructive/20 w-full resize-y rounded-lg border bg-transparent px-3.5 py-3 text-base outline-none focus-visible:ring-3 aria-invalid:ring-3"
          />
          <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3">
            <OptionGroup
              legend="Answer in"
              variant="chips"
              options={OUTPUT_LANGUAGES}
              value={language}
              onChange={setLanguage}
            />
            <div className="ml-auto flex items-center gap-3">
              <span
                id={hintId}
                className={cn(
                  "text-[0.8125rem] tabular-nums",
                  length > MAX_QUESTION_LENGTH ? "text-destructive" : "text-muted-foreground",
                )}
              >
                {length}/{MAX_QUESTION_LENGTH}
                <span className="sr-only"> characters</span>
              </span>
              <Button
                type="submit"
                className="h-10 px-4.5 font-semibold"
                disabled={pending !== null || !!problem}
              >
                {pending ? "Answering…" : "Ask"}
              </Button>
            </div>
          </div>
        </form>
      )}
    </div>
  );
}
