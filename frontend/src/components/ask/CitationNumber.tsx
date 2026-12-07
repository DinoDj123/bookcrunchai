import { cn } from "@/lib/utils";

/** The number of a citation, in the accent colour (section 8.3). The same mark is used in the
 *  answer, in the list of citations under it and in the chapter reader, so one number names one
 *  passage everywhere. */
export function CitationNumber({ position, className }: { position: number; className?: string }) {
  return (
    <span
      className={cn(
        "bg-primary/10 text-primary inline-flex h-5 min-w-5 items-center justify-center rounded px-1 align-[0.1em] text-xs leading-none font-semibold tabular-nums",
        className,
      )}
    >
      {position}
    </span>
  );
}
