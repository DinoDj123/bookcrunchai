import { BookOpen, Check } from "lucide-react";
import type { CSSProperties } from "react";

import { cn } from "@/lib/utils";

/** The lines of the page being read, as a percentage of its width. The highlighter's path in
 *  globals.css (read-pen) ends each line where these say, so change the two together. */
const LINE_WIDTHS = [94, 86, 97, 78, 92, 88, 96, 72, 58];

/** The book is seen from above and a little from the right. Seen straight from the front, a
 *  page standing in the middle of its turn would be edge-on and disappear. */
const VIEW = "rotateY(-16deg) rotateX(48deg)";

/** A page that has been read: grey lines of text, all of them highlighted. */
const READ_PAGE =
  "repeating-linear-gradient(to bottom, transparent 0 3px, var(--input) 3px 8px, transparent 8px 14px), " +
  "repeating-linear-gradient(to bottom, rgb(245 184 61 / 0.55) 0 11px, transparent 11px 14px)";
const PAGE_EDGES = "repeating-linear-gradient(to bottom, #ffffff 0 2px, var(--border) 2px 3px)";
const HIGHLIGHT = "rgb(245 184 61 / 0.6)";
const DARK_COVER = "color-mix(in oklab, var(--primary) 70%, black)";
const PAGE_SHADOW = "rgb(43 53 80 / 0.28), rgb(43 53 80 / 0) 75%";

/** How high a pile of pages stands, in pixels: 2 for no pages, 16 for all of them. */
function pileHeight(share: number): number {
  return 2 + share * 0.14;
}

type Props = {
  /** 0 to 100: how much of the book has been processed. */
  progress: number;
  /** The work is finished: the book closes, comes to rest and a check mark appears. */
  done?: boolean;
  /** A real count to show above the picture, such as "7 of 23 chapters". With null its place
   *  stays empty, so the picture does not jump when the count arrives. */
  counter: string | null;
};

/**
 * An open book that is being read: a highlighter marks the page line by line, then the page
 * turns. The pile of read pages on the left grows with the percentage and the pile on the right
 * shrinks. When the work is done the book closes.
 *
 * Only the two piles follow the percentage; the reading itself is a loop of CSS animations
 * (globals.css, "read-"). It is decoration (aria-hidden): the stage, the percentage and the
 * progress bar next to it say the same to a screen reader. Nothing moves for users who asked
 * for less motion.
 */
export function ReadingAnimation({ progress, done = false, counter }: Props) {
  const percent = done ? 100 : Math.min(100, Math.max(0, progress));
  const readPile = pileHeight(percent);
  const unreadPile = pileHeight(100 - percent);

  return (
    <div aria-hidden="true" className="flex flex-col items-center gap-2 overflow-hidden">
      <div className="flex h-10 items-center">
        {counter && (
          <span
            className={cn(
              "bg-card flex h-[34px] items-center gap-2 rounded-full border px-4 text-[13px] font-semibold tabular-nums shadow-sm",
              !done && "motion-safe:animate-read-tag",
            )}
          >
            <BookOpen className="text-primary size-4" />
            {counter}
          </span>
        )}
      </div>

      {/* The scene is drawn at 400 x 316 and shown smaller: at 0.62 it fits a screen 320 px
          wide, and at 0.74 the stage and the progress bar under it stay on a laptop screen
          without scrolling. The outer box takes the height the smaller scene really fills.
          The 100 px above the book are where a turning page stands up. */}
      <div className="h-[196px] min-[380px]:h-[234px]">
        <div
          className="relative h-[316px] w-[400px] origin-top scale-[0.62] min-[380px]:scale-[0.74]"
          style={{ perspective: 900 }}
        >
          <div
            className={cn(
              "bg-foreground/15 absolute top-[265px] left-[30px] h-[30px] w-[340px] rounded-[50%]",
              done && "motion-safe:animate-read-shadow",
            )}
            style={done ? { transform: "translateY(10px) scaleX(0.5)" } : undefined}
          />

          <div
            className="absolute top-[100px] left-10 h-[210px] w-80"
            style={{ transformStyle: "preserve-3d", transform: VIEW }}
          >
            {/* What moves as a whole: the open book floats, the finished one hops to the middle
                (it is only the right half then, hence the 80 px). */}
            <div
              className={cn(
                "absolute inset-0",
                done ? "motion-safe:animate-read-hop" : "motion-safe:animate-read-float",
              )}
              style={{
                transformStyle: "preserve-3d",
                transform: done ? "translateX(-80px)" : undefined,
              }}
            >
              {done ? (
                <div
                  className="bg-primary absolute -top-[26px] left-40 h-[250px] w-[172px] rounded-[3px_10px_10px_3px]"
                  style={{
                    boxShadow: `inset 0 -4px 0 ${DARK_COVER}, 0 8px 14px rgb(43 53 80 / 0.2)`,
                  }}
                />
              ) : (
                <>
                  <div className="bg-primary absolute -top-[26px] -left-3 h-[250px] w-[344px] rounded-[10px] shadow-[0_8px_14px_rgb(43_53_80/0.2)]" />
                  {/* The left side: the last page that was read, on the pile of read pages. */}
                  <div
                    className="absolute bottom-0 left-0 flex w-40 flex-col"
                    style={{ height: 210 + readPile }}
                  >
                    <div className="relative h-[210px] flex-none rounded-l-md bg-white">
                      <div
                        className="absolute top-[21px] right-[18px] bottom-[30px] left-[22px]"
                        style={{ background: READ_PAGE }}
                      />
                    </div>
                    <div className="flex-1 rounded-bl-md" style={{ background: PAGE_EDGES }} />
                  </div>
                </>
              )}

              {/* The right side: the page being read, on the pile of pages still to read. */}
              <div
                className="absolute bottom-0 left-40 flex w-40 flex-col"
                style={{ height: 210 + unreadPile }}
              >
                <div className="relative h-[210px] flex-none rounded-r-md bg-white">
                  <div
                    className={cn(
                      "absolute top-6 right-[22px] left-[18px] flex flex-col gap-[9px]",
                      !done && "motion-safe:animate-read-lines",
                    )}
                    // --read-line is how many lines are highlighted. The animation counts it
                    // from 0 to 9; in the finished picture the whole page is highlighted.
                    style={
                      done ? ({ "--read-line": LINE_WIDTHS.length } as CSSProperties) : undefined
                    }
                  >
                    {LINE_WIDTHS.map((width, index) => (
                      <div key={index} className="relative h-[5px]" style={{ width: `${width}%` }}>
                        <div
                          className="absolute -top-[3px] -left-[3px] h-[11px] rounded-[3px]"
                          style={{
                            background: HIGHLIGHT,
                            // Nothing before this line's turn, all of it afterwards.
                            width: `clamp(0%, calc((var(--read-line) - ${index}) * 100%), 100%)`,
                          }}
                        />
                        <div className="bg-input relative h-[5px] rounded-[3px]" />
                      </div>
                    ))}
                  </div>
                </div>
                <div className="flex-1 rounded-br-md" style={{ background: PAGE_EDGES }} />
              </div>

              {done ? (
                <>
                  {/* The edge of the pages, under the cover that has closed over them. */}
                  <div
                    className="motion-safe:animate-read-edge absolute top-[204px] left-[163px] h-[17px] w-[163px] origin-top rounded-[0_0_4px_2px]"
                    style={{ background: PAGE_EDGES }}
                  />
                  {/* The left half of the book swings over the right one: first its inside is
                      seen (the read page), then its outside (the front cover). */}
                  <div
                    className="motion-safe:animate-read-close absolute -top-[26px] -left-3 h-[250px] w-[172px] origin-right"
                    style={{
                      transformStyle: "preserve-3d",
                      transform: "translateY(-18px) translateZ(2px) rotateY(180deg)",
                    }}
                  >
                    <div className="bg-primary absolute inset-0 rounded-l-[10px] backface-hidden">
                      <div className="absolute top-2.5 left-3 h-[210px] w-40 rounded-l-md bg-white">
                        <div
                          className="absolute top-[21px] right-[18px] bottom-[30px] left-[22px]"
                          style={{ background: READ_PAGE }}
                        />
                      </div>
                      <div
                        className="absolute top-[220px] left-3 h-4 w-40 rounded-bl-md"
                        style={{ background: PAGE_EDGES }}
                      />
                    </div>
                    <div
                      className="bg-primary absolute inset-0 rounded-[3px_10px_10px_3px] shadow-[inset_8px_0_0_rgb(0_0_0/0.14)] backface-hidden"
                      style={{ transform: "rotateY(180deg)" }}
                    >
                      <div className="absolute top-11 left-[30px] h-2.5 w-24 rounded-full bg-white/90" />
                      <div className="absolute top-16 left-[30px] h-[7px] w-[62px] rounded-full bg-white/55" />
                      <div className="absolute bottom-[26px] left-[30px] text-sm font-bold tracking-wide text-white/90">
                        bookcrunch
                      </div>
                    </div>
                  </div>
                </>
              ) : (
                <>
                  {/* The fold between the two sides. */}
                  <div
                    className="absolute -top-4 bottom-0 left-[140px] w-10"
                    style={{
                      background:
                        "linear-gradient(to right, transparent, rgb(43 53 80 / 0.14) 50%, transparent)",
                    }}
                  />
                  {/* The shadow of the turning page where it lands; half a turn (0.45 s) after
                      the one where it lifts off, below. */}
                  <div
                    className="motion-safe:animate-read-shade absolute left-0 h-[210px] w-40 rounded-l-md opacity-0"
                    style={{
                      top: -readPile,
                      background: `linear-gradient(to left, ${PAGE_SHADOW})`,
                      animationDelay: "0.45s",
                    }}
                  />
                  {/* Everything that lies on the page being read, placed from its top left
                      corner: the corner moves down as the pile under the page gets lower. */}
                  <div
                    className="absolute left-40 h-[210px] w-40"
                    style={{ top: -unreadPile, transformStyle: "preserve-3d" }}
                  >
                    <div
                      className="motion-safe:animate-read-shade absolute inset-0 rounded-r-md opacity-0"
                      style={{ background: `linear-gradient(to right, ${PAGE_SHADOW})` }}
                    />
                    {/* The page that turns. Its front is the page just read; its back is what
                        the left side shows once it has landed. Without motion it stays hidden. */}
                    <div
                      className="motion-safe:animate-read-turn invisible absolute inset-0 origin-left"
                      style={{ transformStyle: "preserve-3d" }}
                    >
                      <div className="absolute inset-0 rounded-r-md bg-white shadow-[-2px_0_8px_rgb(43_53_80/0.12)] backface-hidden">
                        <div
                          className="absolute top-[21px] right-[22px] bottom-[30px] left-[18px]"
                          style={{ background: READ_PAGE }}
                        />
                      </div>
                      <div
                        className="absolute inset-0 rounded-l-md bg-white backface-hidden"
                        style={{ transform: "rotateY(180deg)" }}
                      >
                        <div
                          className="absolute top-[21px] right-[18px] bottom-[30px] left-[22px]"
                          style={{ background: READ_PAGE }}
                        />
                      </div>
                    </div>
                    {/* The highlighter. Three boxes, one movement each: along the lines, the
                        tilt that makes it stand on the page, and the wiggle of writing. */}
                    <div
                      className="motion-safe:animate-read-pen absolute top-0 left-0 h-16 w-3.5"
                      style={{ transformStyle: "preserve-3d", transform: "translate(11px, -37px)" }}
                    >
                      <div
                        className="h-16 w-3.5 origin-bottom"
                        style={{ transform: "rotateX(-62deg) rotate(26deg)" }}
                      >
                        <div className="motion-safe:animate-read-wiggle flex h-16 w-3.5 flex-col">
                          <div className="bg-foreground h-4 rounded-[4px_4px_1px_1px]" />
                          <div className="h-[38px] bg-[#f5b83d] shadow-[inset_-3px_0_0_rgb(0_0_0/0.12)]" />
                          <div
                            className="h-2.5 bg-[#d99a1c]"
                            style={{ clipPath: "polygon(10% 0, 90% 0, 65% 100%, 35% 100%)" }}
                          />
                        </div>
                      </div>
                    </div>
                  </div>
                </>
              )}
            </div>
          </div>

          {done && (
            <div className="bg-success motion-safe:animate-read-pop absolute top-[85px] left-[264px] z-1 flex size-[52px] items-center justify-center rounded-full">
              <Check className="size-[26px] text-white" strokeWidth={3} />
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
