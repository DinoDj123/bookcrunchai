import { cn } from "@/lib/utils";

/**
 * Three small covers and a sentence about the demo library, on the login and registration pages.
 * The titles are those of the demo seed (backend/app/worker/demo_seed.py): if the demo library
 * changes, the sentence must change too.
 *
 * `onSurface`: the card is white with a border, for the grey half of the page; otherwise it is
 * grey, for the white one. The covers have a border of the card's colour, so they look cut apart.
 */
export function DemoBooksCard({
  onSurface = false,
  className,
}: {
  onSurface?: boolean;
  className?: string;
}) {
  const cover = cn(
    "absolute top-1.5 h-21 w-14 rounded border-[1.5px]",
    onSurface ? "border-card" : "border-surface",
  );
  return (
    <div
      className={cn(
        "items-center gap-5 rounded-lg p-5",
        onSurface ? "panel" : "bg-surface",
        className,
      )}
    >
      <span aria-hidden="true" className="relative h-24 w-32 shrink-0">
        <span className={cn(cover, "bg-foreground left-0 -rotate-8")} />
        <span className={cn(cover, "bg-primary left-9")} />
        <span className={cn(cover, "bg-accent-soft left-18 rotate-8")} />
      </span>
      <div className="flex flex-col gap-1">
        <h2 className="font-serif text-[1.1875rem] leading-6 font-semibold">
          Three demo books are waiting inside
        </h2>
        <p className="text-muted-foreground text-sm">
          Pride and Prejudice, The Prince and Meditations are already processed, so you can try the
          summary and questions right away.
        </p>
      </div>
    </div>
  );
}
