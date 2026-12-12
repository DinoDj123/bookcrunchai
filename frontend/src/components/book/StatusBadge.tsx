import { cn } from "@/lib/utils";
import type { BookStatus } from "@/lib/books";

const STATUS: Record<BookStatus, { label: string; dot: string; pill: string }> = {
  uploaded: { label: "Waiting", dot: "bg-subtle", pill: "bg-background border" },
  processing: { label: "Processing", dot: "bg-warning", pill: "bg-warning-soft" },
  ready: { label: "Ready", dot: "bg-success", pill: "bg-success-soft" },
  // The error colour is dark enough for small text (AA on this background).
  failed: { label: "Failed", dot: "bg-destructive", pill: "bg-error-soft text-destructive" },
};

type Props = {
  status: BookStatus;
  /** The percentage of the running job, shown after the word ("Processing · 60%"). */
  progress?: number | null;
  className?: string;
};

/** The status as a pill: a dot in the colour of the status and a word on a pale background. The
 *  word carries the meaning and is in the text colour: the success and warning colours of 8.3 are
 *  too light for small text. */
export function StatusBadge({ status, progress, className }: Props) {
  const { label, dot, pill } = STATUS[status] ?? { label: status, dot: "bg-subtle", pill: "" };
  return (
    <span
      className={cn(
        "text-foreground inline-flex h-6 items-center gap-1.5 rounded-full px-2.5 text-[0.8125rem] font-semibold whitespace-nowrap",
        pill,
        className,
      )}
    >
      <span aria-hidden="true" className={cn("size-1.5 rounded-full", dot)} />
      {label}
      {status === "processing" && progress != null && ` · ${progress}%`}
    </span>
  );
}
