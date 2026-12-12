"use client";

import { Check } from "lucide-react";
import { useId } from "react";

import { cn } from "@/lib/utils";

type Props<T extends string> = {
  legend: string;
  options: readonly { value: T; label: string }[];
  value: T;
  onChange: (value: T) => void;
  /**
   * How the chosen option is shown. "segmented": a white tile, for a setting such as the length.
   * "chips": the accent colour with a check mark, for the language, so the two choices that stand
   * side by side do not look like one control.
   */
  variant?: "segmented" | "chips";
};

/** A choice of one option out of a few, shown as a row of buttons with its name in front.
 *  Underneath it is a group of radio buttons, so the keyboard (arrow keys) and screen readers
 *  work without extra code. */
export function OptionGroup<T extends string>({
  legend,
  options,
  value,
  onChange,
  variant = "segmented",
}: Props<T>) {
  const name = useId();
  return (
    // A legend is laid out by the browser in its own way; floated, it becomes an ordinary item
    // of the row.
    <fieldset className="flex min-w-0 items-center gap-2.5">
      <legend className="text-muted-foreground float-left text-sm">{legend}</legend>
      <div className="bg-surface inline-flex gap-0.5 rounded-lg p-[3px]">
        {options.map((option) => {
          const checked = value === option.value;
          return (
            <label
              key={option.value}
              className={cn(
                "text-muted-foreground has-focus-visible:ring-ring/50 flex h-8 cursor-pointer items-center gap-1.5 rounded-md px-3 text-sm font-semibold whitespace-nowrap has-focus-visible:ring-3",
                checked &&
                  (variant === "chips"
                    ? "bg-accent-softer text-primary inset-ring-primary inset-ring"
                    : "bg-background text-foreground shadow-[0_1px_2px_rgb(43_53_80/0.12)]"),
              )}
            >
              <input
                type="radio"
                name={name}
                value={option.value}
                checked={checked}
                onChange={() => onChange(option.value)}
                className="sr-only"
              />
              {checked && variant === "chips" && <Check aria-hidden="true" className="size-3.5" />}
              {option.label}
            </label>
          );
        })}
      </div>
    </fieldset>
  );
}
