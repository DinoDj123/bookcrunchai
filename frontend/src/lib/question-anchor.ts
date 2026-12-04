// Answers are addressed inside the book page as #question-<id>, for example
// /books/<id>#question-6f1c…. The Ask tab gives every answer that id; an address with it opens
// the book page on the Ask tab at that answer. The chapter reader uses it to lead back to the
// answer whose citation was opened, and a citation link puts it into the address before leaving,
// so the browser's Back button returns there too. Works like lib/chapter-anchor.ts.

const QUESTION_ANCHOR = /^question-[0-9a-f-]{36}$/;

export function questionAnchor(id: string): string {
  return `question-${id}`;
}

/** The question anchor in the page address ("question-6f1c…"), or null if there is none. */
export function currentQuestionAnchor(): string | null {
  const anchor = window.location.hash.slice(1);
  return QUESTION_ANCHOR.test(anchor) ? anchor : null;
}

/** For the onClick of a citation link: remember the answer in the address of the book page
 *  before the reader opens, without a new history entry and without a hashchange event. */
export function rememberQuestion(id: string): void {
  window.history.replaceState(window.history.state, "", `#${questionAnchor(id)}`);
}
