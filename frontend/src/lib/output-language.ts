import { useSyncExternalStore } from "react";

/** The language the model writes in: the summary, its key ideas and the answers (FR-008, FR-011).
 *  The same values as `language` in the summary and question endpoints. */
export type OutputLanguage = "en" | "cnr";

export const OUTPUT_LANGUAGES = [
  { value: "en", label: "English" },
  { value: "cnr", label: "Montenegrin" },
] as const;

const STORAGE_KEY = "bookcrunch.output-language";

// What applies before the first choice.
const DEFAULT: OutputLanguage = "en";

// The choice of this page, for a browser that refuses localStorage (blocked site data): the two
// tabs then still share one choice, it is only forgotten when the page is closed.
let chosen: OutputLanguage = DEFAULT;

const listeners = new Set<() => void>();

function read(): OutputLanguage {
  try {
    const stored = window.localStorage.getItem(STORAGE_KEY);
    // Anything else (nothing stored yet, or a value a later version wrote) is no choice.
    if (stored === "en" || stored === "cnr") return stored;
  } catch {
    // No storage: the choice of this page applies.
  }
  return chosen;
}

function write(language: OutputLanguage) {
  chosen = language;
  try {
    window.localStorage.setItem(STORAGE_KEY, language);
  } catch {
    // No storage: kept in `chosen` only.
  }
  listeners.forEach((listener) => listener());
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  // "storage" is sent to the other windows of the browser, so a book open in two windows shows
  // the same choice in both.
  window.addEventListener("storage", listener);
  return () => {
    listeners.delete(listener);
    window.removeEventListener("storage", listener);
  };
}

/**
 * The output language and the function that changes it. It is one choice for the whole
 * application, shared by the Summary tab and the Ask tab and remembered by the browser
 * (localStorage), so every component that calls this hook shows the same language and follows a
 * change made in another one. Before the first choice it is English.
 */
export function useOutputLanguage(): [OutputLanguage, (language: OutputLanguage) => void] {
  const language = useSyncExternalStore(subscribe, read, () => DEFAULT);
  return [language, write];
}
