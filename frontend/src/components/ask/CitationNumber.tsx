import { cn } from "@/lib/utils";

/** The number of a citation: white on the accent colour (section 8.3). The same mark is used in
 *  the answer, in the list of its sources and in the chapter reader, so one number names one
 *  passage everywhere. */
export function CitationNumber({ position, className }: { position: number; className?: string }) {
  return (
    <span
      className={cn(
        "bg-primary inline-flex h-5 min-w-5 items-center justify-center rounded-[5px] px-1 align-[0.1em] font-sans text-xs leading-none font-bold text-white not-italic tabular-nums",
        className,
      )}
    >
      {position}
    </span>
  );
}
