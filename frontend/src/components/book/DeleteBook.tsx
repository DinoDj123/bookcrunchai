"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { errorMessage } from "@/lib/api";
import { deleteBook } from "@/lib/books";

type Props = {
  bookId: string;
  title: string;
  /** A job of the book is running: the API would refuse with BOOK_BUSY. */
  busy: boolean;
};

/** Delete an own book (FR-015). Two steps instead of a browser dialog: the button asks first,
 *  and only "Delete" in the question deletes. Afterwards the library is shown. */
export function DeleteBook({ bookId, title, busy }: Props) {
  const router = useRouter();
  const [confirming, setConfirming] = useState(false);
  const [deleting, setDeleting] = useState(false);

  async function remove() {
    setDeleting(true);
    try {
      await deleteBook(bookId);
      toast.success(`“${title}” was deleted.`);
      router.push("/");
    } catch (caught) {
      // BOOK_BUSY (a summary started meanwhile) or a lost connection: the message says which.
      toast.error(errorMessage(caught));
      setDeleting(false);
      setConfirming(false);
    }
  }

  if (!confirming) {
    return (
      <Button
        variant="outline"
        size="sm"
        className="w-fit"
        disabled={busy}
        title={busy ? "The book can be deleted once processing has finished." : undefined}
        onClick={() => setConfirming(true)}
      >
        Delete book
      </Button>
    );
  }

  return (
    <div
      role="group"
      aria-label="Confirm deleting the book"
      className="bg-surface flex flex-wrap items-center gap-3 rounded-lg p-3 text-sm"
    >
      <span>Delete this book with its summaries and answers? This cannot be undone.</span>
      <div className="flex gap-2">
        <Button variant="destructive" size="sm" disabled={deleting} onClick={() => void remove()}>
          {deleting ? "Deleting…" : "Delete"}
        </Button>
        <Button
          variant="outline"
          size="sm"
          disabled={deleting}
          autoFocus
          onClick={() => setConfirming(false)}
        >
          Cancel
        </Button>
      </div>
    </div>
  );
}
