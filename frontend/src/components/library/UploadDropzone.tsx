"use client";

import { Lock, PlusIcon, UploadIcon } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { BookMark } from "@/components/Logo";
import { errorMessage } from "@/lib/api";
import { UPLOAD_EXTENSIONS, uploadBook, uploadProblem } from "@/lib/books";
import { cn } from "@/lib/utils";

/**
 * Upload by dropping a file or choosing one (FR-002). The extension and the size are checked
 * before anything is sent; the API checks them again, and the first bytes of the file too.
 *
 * The whole area is the label of a file input, so it works with the mouse, the keyboard and a
 * screen reader without extra code.
 *
 * On a phone (below 640 px) the area is a card aligned to the left, with a few shapes in its top
 * right corner and a button the width of the card; from 640 px it is centred, for dropping a file,
 * with larger shapes and the outline of a book in the bottom left corner.
 */
export function UploadDropzone({ onUploaded }: { onUploaded: (bookId: string) => void }) {
  const [dragging, setDragging] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  async function upload(file: File) {
    const found = uploadProblem(file);
    setProblem(found);
    if (found) return;

    setUploading(true);
    try {
      const { book } = await uploadBook(file);
      onUploaded(book.id);
    } catch (caught) {
      toast.error(errorMessage(caught), {
        action: { label: "Retry", onClick: () => void upload(file) },
      });
    } finally {
      // Also after a successful upload: the library keeps its state while the book page is shown
      // (cacheComponents in next.config.ts), so without this the area would still say
      // "Uploading…" and refuse files when the user comes back.
      setUploading(false);
    }
  }

  function handleDrop(event: React.DragEvent<HTMLLabelElement>) {
    event.preventDefault();
    setDragging(false);
    const file = event.dataTransfer.files[0];
    if (file && !uploading) void upload(file);
  }

  function handleChoose(event: React.ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = ""; // so that choosing the same file again is a change
    if (file) void upload(file);
  }

  return (
    <div className="flex flex-col gap-2">
      <label
        onDragOver={(event) => {
          event.preventDefault(); // without this the browser opens the file instead
          setDragging(true);
        }}
        onDragLeave={(event) => {
          // Moving over a child of the area also "leaves" it; only leaving the area counts.
          if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setDragging(false);
        }}
        onDrop={handleDrop}
        className={cn(
          "bg-background relative isolate flex cursor-pointer flex-col items-start justify-center gap-4 overflow-hidden rounded-lg border-2 border-dashed px-5 py-6 text-left sm:min-h-[23.75rem] sm:items-center sm:gap-5.5 sm:px-8 sm:py-10 sm:text-center",
          "border-input focus-within:border-ring focus-within:ring-ring/50 focus-within:ring-3",
          dragging && "border-primary bg-accent-softer",
          uploading && "cursor-progress opacity-70",
        )}
      >
        {/* While a file is dragged over the area its background is accent-softer and the circle
            blends into it; the ring, the dot and the outline stay. From 640 to 1023 px the
            sentence is almost as wide as the area, so the shapes stay small, in the corner above
            it; from 1024 px they are larger, beside the text. */}
        <span aria-hidden="true" className="pointer-events-none absolute inset-0 -z-10">
          <span className="bg-accent-softer absolute -top-17.5 -right-17.5 size-42.5 rounded-full sm:-top-25 sm:-right-20 sm:size-60 lg:-top-30 lg:-right-25 lg:size-75" />
          <span className="border-primary/20 absolute top-19.5 right-5.5 size-7.5 rounded-full border-[1.5px] sm:top-31 sm:right-8 sm:size-9 lg:top-42 lg:right-24 lg:size-11" />
          <span className="absolute top-16 right-16 size-2 rounded-full bg-[#f5b83d] sm:top-27 sm:right-27 sm:size-2.5 lg:top-37.5 lg:right-47.5 lg:size-3" />
          {/* Only from 640 px: the outline of a book in the bottom left corner. */}
          <BookMark
            strokeWidth={0.8}
            className="text-accent-soft absolute -bottom-20 -left-12.5 hidden size-65 rotate-10 sm:block"
          />
        </span>

        <span className="bg-primary flex size-13 items-center justify-center rounded-[0.875rem] text-white sm:size-16 sm:rounded-[1rem]">
          <UploadIcon aria-hidden="true" className="size-6 sm:size-7" />
        </span>

        <span className="flex flex-col items-start gap-2 sm:items-center">
          {/* On a phone nothing is dragged, so the heading asks for an upload and the sentence and
              "or drag it" are left out. */}
          <span className="font-serif text-[1.375rem] leading-7 font-semibold -tracking-[0.02em] sm:text-[2.125rem] sm:leading-[1.15]">
            {uploading ? (
              "Uploading…"
            ) : dragging ? (
              "Release to upload"
            ) : (
              <>
                <span className="max-sm:hidden">Drop a book here</span>
                <span className="sm:hidden">Upload a book</span>
              </>
            )}
          </span>
          <span className="text-muted-foreground hidden max-w-[32.5rem] text-base sm:block">
            Get a summary in five minutes and ask the book questions. Every answer shows the passage
            it came from.
          </span>
        </span>

        <span className="flex w-full flex-col items-stretch gap-3 sm:w-auto sm:items-center">
          {/* Looks like a button; the control is the file input below, which the whole area
              labels. */}
          <span className="bg-primary flex h-12 w-full items-center justify-center gap-2.5 rounded-lg px-5.5 text-[0.9375rem] font-semibold text-white sm:inline-flex sm:h-11 sm:w-auto">
            <PlusIcon aria-hidden="true" className="size-4.5" strokeWidth={2.2} />
            {uploading ? "Uploading…" : "Choose a file"}
          </span>
          <span className="text-muted-foreground hidden text-sm sm:block">
            or drag it anywhere into this box
          </span>
        </span>

        <span className="text-muted-foreground flex flex-wrap items-center justify-start gap-2 text-[0.8125rem] sm:justify-center">
          <span className="bg-surface flex h-7 items-center rounded-full px-3 font-semibold">
            EPUB
          </span>
          <span className="bg-surface flex h-7 items-center rounded-full px-3 font-semibold">
            PDF
          </span>
          <span>up to 50 MB</span>
        </span>

        {/* The id lets the button of the empty "My books" open this input too. */}
        <input
          id="book-file"
          type="file"
          accept={UPLOAD_EXTENSIONS.join(",")}
          disabled={uploading}
          onChange={handleChoose}
          aria-describedby={problem ? "upload-note upload-problem" : "upload-note"}
          className="sr-only"
        />
      </label>
      {/* Outside the label, so it is the description of the file input and not part of its name.
          The second sentence is FR-015: every book query is filtered by owner. */}
      <p
        id="upload-note"
        className="text-muted-foreground flex items-start gap-2.5 px-1 text-sm sm:items-center sm:justify-center sm:gap-2 sm:text-center sm:text-[0.8125rem]"
      >
        <Lock aria-hidden="true" className="mt-0.5 size-4.5 shrink-0 sm:mt-0 sm:size-4" />
        <span>
          Upload only books you have the right to use. Your books are never visible to other users.
        </span>
      </p>
      {/* Always in the page, so that a screen reader announces the text when it appears. */}
      <p id="upload-problem" role="alert" className="text-destructive text-sm empty:hidden">
        {problem}
      </p>
    </div>
  );
}
