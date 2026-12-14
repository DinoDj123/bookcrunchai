import { cn } from "@/lib/utils";

/** The mark of the application: an open book drawn as a line in the current colour. Used in the
 *  logo, and larger and thinner as decoration on the login page and in the empty library. */
export function BookMark({
  className,
  strokeWidth = 1.6,
}: {
  className?: string;
  strokeWidth?: number;
}) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={strokeWidth}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      className={className}
    >
      <path d="M12 6.5C10 5 7 4.5 3.5 5v13c3.5-.5 6.5 0 8.5 1.5 2-1.5 5-2 8.5-1.5V5C17 4.5 14 5 12 6.5z" />
      <path d="M12 6.5v13" />
    </svg>
  );
}

/** The name of the application with its mark in the accent colour.
 *  Used in the header of every page and on the login and registration pages. */
export function Logo({ className }: { className?: string }) {
  return (
    <span className={cn("text-foreground inline-flex items-center gap-2.5", className)}>
      <BookMark className="text-primary size-6 shrink-0" />
      <span className="font-serif text-xl font-semibold">
        bookcrunch<span className="text-muted-foreground font-normal">.ai</span>
      </span>
    </span>
  );
}
