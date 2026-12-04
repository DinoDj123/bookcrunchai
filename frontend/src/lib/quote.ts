// Finding a citation's quote in its passage, for the chapter reader (FR-011).
//
// The backend accepts a quote if it is a verbatim part of the passage after whitespace is
// collapsed: every run of spaces and line breaks counts as one space (pipeline contract,
// section 11, validate_answer rule 5). So a plain search may miss it, for example when the quote
// runs across the blank line between two paragraphs. The search here collapses whitespace the
// same way and maps the match back to the original text.

/** A part of the original text: from `start` up to, but not including, `end`. */
export type Span = { start: number; end: number };

/** A piece of a paragraph, marked if it belongs to the quote. */
export type Segment = { text: string; marked: boolean };

/** Python's str.split() (used by the backend) and JavaScript's \s agree on every space a book
 *  is likely to contain: spaces, tabs, line breaks and the Unicode spaces. */
const SPACE = /\s/;

/** Where `quote` is in `text`, comparing both with whitespace collapsed, or null if it is not
 *  there. The first occurrence wins. Case and punctuation must match, as in the backend. */
export function findQuote(text: string, quote: string): Span | null {
  const target = quote.split(/\s+/).filter(Boolean).join(" ");
  if (target === "") return null;

  // The text with whitespace collapsed, and for every character of it where it came from.
  let collapsed = "";
  const origin: number[] = [];
  for (let index = 0; index < text.length; index++) {
    if (SPACE.test(text[index])) {
      if (collapsed !== "" && !collapsed.endsWith(" ")) {
        collapsed += " ";
        origin.push(index);
      }
    } else {
      collapsed += text[index];
      origin.push(index);
    }
  }

  const found = collapsed.indexOf(target);
  if (found === -1) return null;
  return { start: origin[found], end: origin[found + target.length - 1] + 1 };
}

/** The paragraphs of a passage (separated by a blank line, pipeline contract section 2), each
 *  cut into pieces so that the part inside `mark` can be highlighted. A quote that runs across
 *  paragraphs is marked in each of them. */
export function paragraphSegments(text: string, mark: Span | null): Segment[][] {
  const paragraphs: Segment[][] = [];
  let start = 0;
  for (;;) {
    const found = text.indexOf("\n\n", start);
    const end = found === -1 ? text.length : found;
    if (text.slice(start, end).trim() !== "") paragraphs.push(segments(text, start, end, mark));
    if (found === -1) return paragraphs;
    start = found + 2;
  }
}

function segments(text: string, start: number, end: number, mark: Span | null): Segment[] {
  if (mark === null || mark.end <= start || mark.start >= end) {
    return [{ text: text.slice(start, end), marked: false }];
  }
  const from = Math.max(start, mark.start);
  const to = Math.min(end, mark.end);
  return [
    { text: text.slice(start, from), marked: false },
    { text: text.slice(from, to), marked: true },
    { text: text.slice(to, end), marked: false },
  ].filter((segment) => segment.text !== "");
}
