from pathlib import Path

import pytest

from app.parsing.contract import (
    FileFormat,
    ParseError,
    ParseErrorCode,
    count_words,
    validate_parsed_book,
)
from app.parsing.parser import parse_book

from .builders import make_epub, make_pdf, paragraphs
from .test_epub import GUTENBERG_FOOTER, GUTENBERG_HEADER

BOOKS = Path(__file__).parent.parent / "fixtures" / "books"


def test_synthetic_epub_end_to_end(tmp_path: Path) -> None:
    path = make_epub(
        tmp_path,
        title="A Small Book.",
        author="  Ann   Writer ",
        language="en-US",
        docs=[("a.xhtml", "<h2>Chapter 1</h2>" + paragraphs(5)), ("b.xhtml", paragraphs(5))],
    )
    book = parse_book(path)
    validate_parsed_book(book)
    assert (book.title, book.author, book.language) == ("A Small Book", "Ann Writer", "en")
    assert book.title_from_metadata is True
    assert book.file_format is FileFormat.EPUB
    assert book.chapters_detected is False
    assert [c.title for c in book.chapters] == ["Part 1"]
    assert book.word_count == 2 + 10 * 10


def test_title_falls_back_to_file_name(tmp_path: Path) -> None:
    path = make_epub(
        tmp_path,
        title=None,
        author=None,
        language="not a language",
        docs=[("a.xhtml", "<p>x</p>")],
        name="my_great-book.epub",
    )
    book = parse_book(path)
    validate_parsed_book(book)
    assert (book.title, book.author, book.language) == ("my great book", None, None)
    assert book.title_from_metadata is False


STORED_NAME = "3f2a1b2c-1d2e-4f50-9a8b-0c1d2e3f4a5b"  # uploads are stored as <uuid>.<ext>


def test_epub_without_a_metadata_title_says_so(tmp_path: Path) -> None:
    """Contract 1.1: the worker then keeps the title from the upload instead of the UUID."""
    path = make_epub(
        tmp_path, title=None, docs=[("a.xhtml", "<p>x</p>")], name=f"{STORED_NAME}.epub"
    )
    book = parse_book(path)
    validate_parsed_book(book)
    assert book.title == "3f2a1b2c 1d2e 4f50 9a8b 0c1d2e3f4a5b"
    assert book.title_from_metadata is False


def test_pdf_without_a_metadata_title_says_so(tmp_path: Path) -> None:
    lines = [
        (f"line {i} of ordinary words on the page", 50.0, 100.0 + 12 * i, 10.0) for i in range(5)
    ]
    path = make_pdf(tmp_path, [lines], name=f"{STORED_NAME}.pdf")
    book = parse_book(path)
    validate_parsed_book(book)
    assert book.title == "3f2a1b2c 1d2e 4f50 9a8b 0c1d2e3f4a5b"
    assert book.title_from_metadata is False


def test_untitled_is_not_a_metadata_title(tmp_path: Path) -> None:
    path = make_epub(tmp_path, title=None, docs=[("a.xhtml", "<p>x</p>")], name="_.epub")
    book = parse_book(path)
    validate_parsed_book(book)
    assert book.title == "Untitled"
    assert book.title_from_metadata is False


@pytest.mark.parametrize("name", ["pride-and-prejudice.epub", "meditations.epub", "the-prince.pdf"])
def test_real_books_have_a_metadata_title(name: str) -> None:
    book = parse_book(BOOKS / name)
    validate_parsed_book(book)
    assert book.title_from_metadata is True


def test_long_title_and_author_are_cut_at_a_word(tmp_path: Path) -> None:
    path = make_epub(
        tmp_path, title="word " * 200, author="name " * 100, docs=[("a.xhtml", "<p>x</p>")]
    )
    book = parse_book(path)
    validate_parsed_book(book)
    assert len(book.title) <= 500 and book.title.endswith("word")
    assert len(book.author or "") <= 300 and (book.author or "").endswith("name")


def test_only_boilerplate_is_empty_book(tmp_path: Path) -> None:
    path = make_epub(tmp_path, docs=[("a.xhtml", GUTENBERG_HEADER + GUTENBERG_FOOTER)])
    with pytest.raises(ParseError) as info:
        parse_book(path)
    assert info.value.code is ParseErrorCode.EMPTY_BOOK


@pytest.mark.parametrize(
    ("name", "title", "author"),
    [
        ("pride-and-prejudice.epub", "Pride and Prejudice", "Jane Austen"),
        ("meditations.epub", "Meditations", "Marcus Aurelius"),
    ],
)
def test_real_epub_smoke(name: str, title: str, author: str) -> None:
    book = parse_book(BOOKS / name)
    validate_parsed_book(book)
    assert (book.title, book.author, book.language) == (title, author, "en")
    assert book.file_format is FileFormat.EPUB
    for chapter in book.chapters:
        for paragraph in chapter.paragraphs:
            assert "Project Gutenberg" not in paragraph.text
            assert "PROJECT GUTENBERG" not in paragraph.text
    assert book.word_count == sum(count_words(p.text) for c in book.chapters for p in c.paragraphs)


@pytest.mark.parametrize("name", ["pride-and-prejudice.epub", "meditations.epub"])
def test_real_epub_is_deterministic(name: str) -> None:
    assert parse_book(BOOKS / name).to_dict() == parse_book(BOOKS / name).to_dict()


def test_synthetic_pdf_end_to_end(tmp_path: Path) -> None:
    lines = [
        (
            f"line {i} of ordinary words that fill a whole line of the page",
            50.0,
            100.0 + 12 * i,
            10.0,
        )
        for i in range(10)
    ]
    path = make_pdf(
        tmp_path,
        [lines, lines],
        footer_numbers=True,
        metadata={"title": "Microsoft Word - draft.docx", "author": "Ann Writer"},
        language="en-US",
        name="my_pdf-book.pdf",
    )
    book = parse_book(path)
    validate_parsed_book(book)
    assert (book.title, book.author, book.language) == ("my pdf book", "Ann Writer", "en")
    assert book.title_from_metadata is False  # the placeholder title was ignored
    assert book.file_format is FileFormat.PDF
    assert [p.page for c in book.chapters for p in c.paragraphs] == [1]


def test_real_pdf_smoke() -> None:
    book = parse_book(BOOKS / "the-prince.pdf")
    validate_parsed_book(book)
    assert (book.title, book.author, book.language) == ("The Prince", "Nicolo Machiavelli", None)
    assert book.file_format is FileFormat.PDF
    assert book.chapters_detected is True
    assert sum(c.kind.value == "chapter" for c in book.chapters) == 26
    pages = [p.page for c in book.chapters for p in c.paragraphs]
    assert pages[0] == 1 and pages == sorted(pages)  # type: ignore[type-var]
    assert book.to_dict() == parse_book(BOOKS / "the-prince.pdf").to_dict()
