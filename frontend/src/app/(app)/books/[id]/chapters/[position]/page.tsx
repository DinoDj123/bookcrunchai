import type { Metadata } from "next";
import { Suspense } from "react";

import { ChapterReader, ReaderSkeleton } from "@/components/reader/ChapterReader";

export const metadata: Metadata = { title: "Chapter – bookcrunch.ai" };

/** The chapter reader: /books/<id>/chapters/<position>, and from a citation
 *  ?chunk=…&cite=…&quote=…&question=… (lib/questions.ts, citationHref). */
export default function ChapterPage() {
  return (
    // ChapterReader reads the book, the chapter and the citation from the address (useParams,
    // useSearchParams), which are known only at request time; with Cache Components such a
    // component must be inside Suspense, as on the book page.
    <Suspense fallback={<ReaderSkeleton />}>
      <ChapterReader />
    </Suspense>
  );
}
