import { Sparkles } from "lucide-react";
import type { CSSProperties } from "react";

/** The lines of the summary card, as a percentage of its width. */
const LINE_WIDTHS = [96, 82, 92, 70, 88, 94, 76, 58];
/** When each of the three flying pages starts, in seconds: one leaves every 0.6 s. */
const PAGE_DELAYS = [0, 0.6, 1.2];

/** How thick the book is, in pixels. */
const THICKNESS = 20;
const HALF = THICKNESS / 2;

const PAGE_EDGES_ACROSS =
  "repeating-linear-gradient(to right, #ffffff 0 2px, var(--border) 2px 3px)";
const PAGE_EDGES_DOWN =
  "repeating-linear-gradient(to bottom, #ffffff 0 2px, var(--border) 2px 3px)";
const DARK_COVER = "color-mix(in oklab, var(--primary) 70%, black)";
const BACK_COVER = "color-mix(in oklab, var(--primary) 85%, black)";

/** The six sides of the 120 x 160 book, each placed in 3D by hand. */
const SIDES: Record<string, CSSProperties> = {
  spine: { left: -HALF, top: 0, width: THICKNESS, height: 160, transform: "rotateY(-90deg)" },
  foreEdge: {
    left: 120 - HALF,
    top: 3,
    width: THICKNESS,
    height: 154,
    transform: "rotateY(90deg)",
  },
  top: { left: 3, top: -HALF, width: 114, height: THICKNESS, transform: "rotateX(90deg)" },
  bottom: {
    left: 3,
    top: 160 - HALF,
    width: 114,
    height: THICKNESS,
    transform: "rotateX(-90deg)",
  },
  back: { transform: `rotateY(180deg) translateZ(${HALF}px)` },
  front: { transform: `translateZ(${HALF}px)` },
};

/**
 * A book that is "crunched" into a summary: pages fly from the book into a summary card, whose
 * lines are written and wiped in a loop. The summary job reports no percentage, so the picture
 * shows only that the work is going on.
 *
 * It is decoration (aria-hidden): the text and the progress bar next to it say the same to a
 * screen reader. Nothing moves for users who asked for less motion.
 */
export function CrunchAnimation() {
  return (
    <div aria-hidden="true" className="flex flex-col items-center overflow-hidden">
      {/* The scene is drawn at 400 x 250 and shown smaller on a phone: at 0.62 it fits a screen
          320 px wide, at 0.72 one of 380 px. The outer box takes the height the smaller scene
          really fills. */}
      <div className="h-[155px] min-[380px]:h-[180px] sm:h-[250px]">
        <div
          className="relative h-[250px] w-[400px] origin-top scale-[0.62] min-[380px]:scale-[0.72] sm:scale-100"
          style={{ perspective: 900 }}
        >
          <div className="bg-foreground/15 absolute top-[222px] left-7 h-[18px] w-[150px] rounded-[50%]" />

          <div
            className="motion-safe:animate-crunch-hop absolute top-[60px] left-10 z-3 h-40 w-[120px]"
            style={{ transformStyle: "preserve-3d", transform: "rotateY(-30deg) rotateX(10deg)" }}
          >
            <div
              className="absolute rounded-[3px]"
              style={{ ...SIDES.spine, background: DARK_COVER }}
            />
            <div
              className="absolute"
              style={{ ...SIDES.foreEdge, background: PAGE_EDGES_ACROSS }}
            />
            <div className="absolute" style={{ ...SIDES.top, background: PAGE_EDGES_DOWN }} />
            <div className="bg-border absolute" style={SIDES.bottom} />
            <div
              className="absolute inset-0 rounded-[3px_8px_8px_3px]"
              style={{ ...SIDES.back, background: BACK_COVER }}
            />
            <div
              className="bg-primary absolute inset-0 rounded-[3px_8px_8px_3px] shadow-[inset_6px_0_0_rgb(0_0_0/0.12)]"
              style={SIDES.front}
            >
              <div className="absolute top-[34px] left-[18px] h-2 w-[72px] rounded-full bg-white/90" />
              <div className="absolute top-[50px] left-[18px] h-1.5 w-12 rounded-full bg-white/55" />
              <div className="absolute bottom-4 left-[18px] text-[10px] font-bold tracking-wide text-white/85">
                bookcrunch
              </div>
            </div>
          </div>

          {/* Behind the book (z-index), so each page seems to come out of it. Without motion
              they stay hidden: a page frozen in the air would mean nothing. */}
          {PAGE_DELAYS.map((delay) => (
            <div
              key={delay}
              className="bg-card motion-safe:animate-crunch-fly absolute top-[72px] left-[82px] z-2 h-[46px] w-9 rounded-[3px] border opacity-0 shadow-sm"
              style={{ animationDelay: `${delay}s` }}
            >
              <div className="bg-primary absolute top-[7px] left-[7px] h-[3px] w-3.5 rounded-full" />
              <div
                className="absolute inset-x-[7px] top-[15px] bottom-[7px]"
                style={{
                  background:
                    "repeating-linear-gradient(to bottom, var(--border) 0 2px, transparent 2px 6px)",
                }}
              />
            </div>
          ))}

          <div
            className="bg-card motion-safe:animate-crunch-gulp absolute top-10 left-[252px] z-1 flex h-[196px] w-[140px] flex-col gap-[7px] rounded-[10px] border p-3.5 shadow-md"
            // In `transform`, like the animation's frames: Tailwind's rotate-3 sets the separate
            // `rotate` property, which would be added to them.
            style={{ transform: "rotate(3deg)" }}
          >
            <div className="text-primary flex items-center gap-1.5 text-[11px] font-bold tracking-wider uppercase">
              <Sparkles className="text-warning size-3" />
              Summary
            </div>
            <div className="bg-foreground h-[9px] w-[78%] rounded-full" />
            {LINE_WIDTHS.map((width, index) => (
              <div
                key={index}
                className="bg-border/50 relative h-1.5 rounded-full"
                style={{ width: `${width}%` }}
              >
                {/* Without motion the lines are shown written, but pale. */}
                <div
                  className="bg-primary motion-safe:animate-crunch-write absolute inset-y-0 left-0 w-0 rounded-full motion-reduce:w-full motion-reduce:opacity-30"
                  style={{ animationDelay: `${index * 0.6}s` }}
                />
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
