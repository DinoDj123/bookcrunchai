"use client";

import { PlusIcon, UploadIcon } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { errorMessage } from "@/lib/api";
import { UPLOAD_EXTENSIONS, uploadBook, uploadProblem } from "@/lib/books";
import { cn } from "@/lib/utils";

/**
 * Upload by dropping a file or choosing one (FR-002). The extension and the size are checked
 * before anything is sent; the API checks them again, and the first bytes of the file too.
 *
 * The whole area is the label of a file input, so it works with the mouse, the keyboard and a
 * screen reader without extra code.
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
          "bg-background flex cursor-pointer flex-col items-center justify-center gap-4 rounded-lg border-2 border-dashed px-5 py-7 text-center sm:min-h-[23.75rem] sm:gap-5.5 sm:px-8 sm:py-10",
          "border-input focus-within:border-ring focus-within:ring-ring/50 focus-within:ring-3",
          dragging && "border-primary bg-accent-softer",
          uploading && "cursor-progress opacity-70",
        )}
      >
        <span
          className={cn(
            "flex size-16 items-center justify-center rounded-full",
            dragging ? "bg-primary text-white" : "bg-accent-soft text-primary",
          )}
        >
          <UploadIcon aria-hidden="true" className="size-7" />
        </span>

        <span className="flex flex-col items-center gap-2">
          {/* On a phone nothing is dragged, so the heading is left to screen readers and the
              button below is the whole invitation. */}
          <span className="sr-only font-serif text-[2.125rem] leading-[1.15] font-semibold -tracking-[0.02em] sm:not-sr-only">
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

        <span className="flex flex-col items-center gap-3">
          {/* Looks like a button; the control is the file input below, which the whole area
              labels. */}
          <span className="bg-primary inline-flex h-11 items-center gap-2.5 rounded-lg px-5.5 text-[0.9375rem] font-semibold text-white">
            <PlusIcon aria-hidden="true" className="size-4.5" strokeWidth={2.2} />
            {uploading ? "Uploading…" : "Choose a file"}
          </span>
          <span className="text-muted-foreground hidden text-sm sm:block">
            or drag it anywhere into this box
          </span>
        </span>

        <span className="text-muted-foreground flex flex-wrap items-center justify-center gap-2 text-[0.8125rem]">
          <span className="bg-surface flex h-7 items-center rounded-full px-3 font-semibold">
            EPUB
          </span>
          <span className="bg-surface flex h-7 items-center rounded-full px-3 font-semibold">
            PDF
          </span>
          <span>up to 50 MB</span>
        </span>

        <input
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
      <p id="upload-note" className="text-muted-foreground text-center text-[0.8125rem]">
        Upload only books you have the right to use. Your books are never visible to other users.
      </p>
      {/* Always in the page, so that a screen reader announces the text when it appears. */}
      <p id="upload-problem" role="alert" className="text-destructive text-sm empty:hidden">
        {problem}
      </p>
    </div>
  );
}
