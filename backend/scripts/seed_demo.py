"""Load the demo library (FR-015): three public-domain books, processed in advance with all four
summaries (5 and 15 minutes, English and Montenegrin). See app/worker/demo_seed.py.

Run it where the API runs, with the worker running (it does the processing):

    docker compose exec api python scripts/seed_demo.py --wait      # locally
    railway ssh  (backend service), then  python scripts/seed_demo.py --wait

Without --wait it does one pass and prints where every book stands; run it again later to queue
the summaries of books that have become ready. With --wait it repeats the pass every --interval
seconds until nothing is queued or running. Running it again is always safe: it adds nothing
twice, and it queues failed books and summaries again (once per run).

Other EPUB or PDF files can be given instead of the three default books:

    python scripts/seed_demo.py --wait path/to/book.epub

Calls the model through the worker, so it costs what processing the books costs (about 0.10 USD
for the largest test book with all four summaries, specification Appendix D); every book has the
usual cost limit (BOOK_COST_LIMIT_USD).
"""

import argparse
import asyncio
import sys
import time
from pathlib import Path

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.worker.demo_seed import (
    DEMO_BOOKS,
    SUMMARY_KINDS,
    BookReport,
    demo_book_from_file,
    seed_pass,
)
from app.worker.queue import create_redis_pool


def print_reports(reports: list[BookReport]) -> None:
    print(time.strftime("%H:%M:%S"))
    for report in reports:
        action = f" ({report.action})" if report.action else ""
        print(f"  {report.title}: {report.status}{action}")
        if report.summaries:
            kinds = (f"{length}/{language}" for length, language in SUMMARY_KINDS)
            print("    " + "  ".join(f"{kind} {report.summaries[kind]}" for kind in kinds))


async def main() -> int:
    parser = argparse.ArgumentParser(description="Load the demo library.")
    parser.add_argument("files", nargs="*", type=Path, help="EPUB or PDF files (default: 3 books)")
    parser.add_argument("--wait", action="store_true", help="repeat until everything is done")
    parser.add_argument("--interval", type=int, default=20, help="seconds between passes")
    parser.add_argument("--timeout", type=int, default=3600, help="seconds to wait at most")
    args = parser.parse_args()

    books = tuple(demo_book_from_file(path) for path in args.files) or DEMO_BOOKS
    storage_dir = Path(get_settings().storage_dir)
    queue = await create_redis_pool()
    deadline = time.monotonic() + args.timeout
    retry_failed = True  # only in the first pass, so a failure is not retried for ever
    try:
        while True:
            async with SessionLocal() as session:
                reports = await seed_pass(
                    session, queue, storage_dir, books, retry_failed=retry_failed
                )
            retry_failed = False
            print_reports(reports)
            pending = any(report.pending for report in reports)
            if not args.wait or not pending:
                break
            if time.monotonic() > deadline:
                print("Stopped waiting (--timeout); the worker carries on. Run the script again.")
                return 1
            await asyncio.sleep(args.interval)
    finally:
        await queue.aclose()

    if any(report.failed for report in reports):
        print("Something failed: see the job's error in the log, then run the script again.")
        return 1
    if pending:
        print("Still being processed. Run the script again later, or use --wait.")
    else:
        print("The demo library is ready.")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
