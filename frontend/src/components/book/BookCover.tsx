import type { BookStatus } from "@/lib/books";
import { cn } from "@/lib/utils";

/** The four covers a book can get. Light covers show the progress bar in the accent colour, dark
 *  ones in white. */
const COVERS = [
  {
    cover: "bg-foreground border-foreground",
    author: "text-[#c9cfdc]",
    title: "text-white",
    bar: "bg-white",
  },
  {
    cover: "bg-primary border-primary",
    author: "text-[#dce5fb]",
    title: "text-white",
    bar: "bg-white",
  },
  {
    cover: "bg-accent-soft border-accent-soft",
    author: "text-[#4a5675]",
    title: "",
    bar: "bg-primary",
  },
  {
    cover: "bg-surface border-border",
    author: "text-muted-foreground",
    title: "italic",
    bar: "bg-primary",
  },
] as const;

/** A book that could not be processed: a white cover with a pale red border and muted text. */
const FAILED = {
  cover: "bg-background border-[#e8b4ae]",
  author: "text-muted-foreground",
  title: "text-muted-foreground",
  bar: "bg-primary",
};

/** Always the same cover for the same book: the characters of its id, added up. */
function coverFor(seed: string) {
  let sum = 0;
  for (const character of seed) sum += character.codePointAt(0) ?? 0;
  return COVERS[sum % COVERS.length];
}

type Props = {
  /** What the colour is chosen from: the book's id. */
  seed: string;
  title: string;
  author: string | null;
  status?: BookStatus;
  /** The percentage of the running job; draws a bar along the bottom edge. */
  progress?: number | null;
  /** "grid" fills the width of its column in the library; "small" is the fixed cover on the
   *  book page (84 by 126 px, 64 by 96 px on a phone). */
  size?: "grid" | "small";
  className?: string;
};

/**
 * A drawn cover for a book, since uploads have no picture: the author at the top, the title in
 * the serif at the bottom. The title wraps inside the cover, anywhere in a long word if it must,
 * and is cut after a few lines, so it never sticks out.
 *
 * It is decoration (aria-hidden): the title and the author are always written next to it.
 */
export function BookCover({
  seed,
  title,
  author,
  status,
  progress,
  size = "grid",
  className,
}: Props) {
  const look = status === "failed" ? FAILED : coverFor(seed);
  const small = size === "small";
  return (
    <span
      aria-hidden="true"
      className={cn(
        "relative flex shrink-0 flex-col justify-between overflow-hidden rounded-md border",
        small
          ? "h-24 w-16 p-1.5 sm:h-[7.875rem] sm:w-[5.25rem] sm:p-2"
          : "aspect-[2/3] w-full px-3.5 py-4 shadow-[0_1px_2px_rgb(43_53_80/0.08)]",
        look.cover,
        className,
      )}
    >
      <span
        className={cn(
          "line-clamp-2 font-semibold uppercase",
          small
            ? "text-[0.4375rem] tracking-[0.1em] sm:text-[0.5rem]"
            : "text-[0.625rem] tracking-[0.12em]",
          look.author,
        )}
      >
        {author ?? "Unknown author"}
      </span>
      <span
        className={cn(
          "font-serif wrap-anywhere hyphens-auto",
          small
            ? "line-clamp-4 text-[0.625rem] font-semibold sm:text-[0.6875rem]"
            : "line-clamp-5 text-[1.1875rem] sm:text-[1.375rem]",
          "leading-[1.15]",
          look.title,
        )}
      >
        {title}
      </span>
      {progress != null && (
        <span
          className={cn("absolute bottom-0 left-0 h-1", look.bar)}
          style={{ width: `${Math.min(100, Math.max(0, progress))}%` }}
        />
      )}
    </span>
  );
}
