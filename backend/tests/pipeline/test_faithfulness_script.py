"""scripts/pipeline_faithfulness.py without the network: claims, sample and score (FR-016)."""

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest
from openpyxl import Workbook

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "pipeline_faithfulness.py"


def load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("pipeline_faithfulness", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look the module up by name
    spec.loader.exec_module(module)
    return module


faithfulness = load_script()

SUMMARY = {
    "overview": "Machiavelli writes for Lorenzo de' Medici. He describes kinds of states.",
    "chapters": [
        {
            "chapter_position": 3,
            "title": "Chapter I",
            "content": "States are republics or principalities.\n\nSome are new. Mr. Smith agrees!",
        },
        {"chapter_position": 5, "title": "Chapter III", "content": "Mixed states are hard."},
    ],
    "key_ideas": [
        {"text": "- A prince should be feared rather than loved.", "chapter_position": 7},
    ],
    "word_count": 30,
}


def make_claims(count: int, book: str = "The Prince", language: str = "en") -> list:
    return [
        faithfulness.Claim(f"c{n}", book, language, "chapter", 1, "One", f"Claim {n}.")
        for n in range(count)
    ]


def test_summary_is_split_into_claims_with_their_sections() -> None:
    claims = faithfulness.claims_from_summary(
        SUMMARY, book="The Prince", language="en", chapter_titles={7: "Chapter V"}
    )

    rows = [(c.section, c.chapter_position, c.chapter_title, c.claim) for c in claims]
    assert rows == [
        ("overview", None, "", "Machiavelli writes for Lorenzo de' Medici."),
        ("overview", None, "", "He describes kinds of states."),
        ("chapter", 3, "Chapter I", "States are republics or principalities."),
        ("chapter", 3, "Chapter I", "Some are new."),
        ("chapter", 3, "Chapter I", "Mr. Smith agrees!"),  # no cut after "Mr."
        ("chapter", 5, "Chapter III", "Mixed states are hard."),
        ("key_idea", 7, "Chapter V", "A prince should be feared rather than loved."),
    ]
    assert [c.claim_id for c in claims][:2] == ["the-prince-en-001", "the-prince-en-002"]
    assert claims[-1].claim_id == "the-prince-en-007"
    assert {(c.book, c.language) for c in claims} == {("The Prince", "en")}


def test_sample_is_the_same_with_the_same_seed_and_keeps_the_order() -> None:
    groups = {("A", "en"): make_claims(60, "A", "en"), ("A", "cnr"): make_claims(40, "A", "cnr")}

    first, short = faithfulness.sample_claims(groups, size=25, seed=2026)
    second, _ = faithfulness.sample_claims(groups, size=25, seed=2026)
    other, _ = faithfulness.sample_claims(groups, size=25, seed=1)

    assert first == second
    assert first != other
    assert short == []
    for language in ("en", "cnr"):
        chosen = [c for c in first if c.language == language]
        assert len(chosen) == 25
        assert len(set(chosen)) == 25
        numbers = [int(c.claim_id[1:]) for c in chosen]
        assert numbers == sorted(numbers)  # in the order of the summary


def test_a_group_with_fewer_claims_than_the_sample_is_taken_whole_and_reported() -> None:
    groups = {("A", "en"): make_claims(10, "A", "en"), ("B", "en"): make_claims(30, "B", "en")}

    sample, short = faithfulness.sample_claims(groups, size=25, seed=2026)

    assert [c for c in sample if c.book == "A"] == groups[("A", "en")]
    assert sum(c.book == "B" for c in sample) == 25
    assert short == [("A", "en", 10)]


def write_labelled(path: Path, rows: list[tuple[str, str, str, str | None]]) -> None:
    """A claims.xlsx as a labeller leaves it: (claim_id, book, language, label)."""
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet.title = "claims"
    sheet.append(list(faithfulness.COLUMNS))
    for claim_id, book, language, label in rows:
        values = dict.fromkeys(faithfulness.COLUMNS) | {
            "claim_id": claim_id,
            "book": book,
            "language": language,
            "section": "chapter",
            "claim": f"Claim {claim_id}.",
            "label": label,
            "note": "wrong name" if label and label.startswith("not") else None,
        }
        sheet.append([values[name] for name in faithfulness.COLUMNS])
    workbook.save(path)


def test_score_counts_labels_and_rates_per_book_and_language(tmp_path: Path) -> None:
    path = tmp_path / "claims.xlsx"
    write_labelled(
        path,
        [
            ("p1", "The Prince", "en", "supported"),
            ("p2", "The Prince", "en", "supported"),
            ("p3", "The Prince", "en", "Partially"),  # case and spaces are forgiven
            ("p4", "The Prince", "en", "not supported"),
            ("p5", "The Prince", "cnr", "supported"),
            ("p6", "The Prince", "cnr", "partially"),
        ],
    )

    result = faithfulness.score(faithfulness.read_labels(path))

    english, montenegrin = result["by_book_and_language"]
    assert english["book"] == "The Prince" and english["language"] == "en"
    assert (english["claims"], english["supported"], english["partially"]) == (4, 2, 1)
    assert english["not_supported"] == 1
    assert english["faithfulness"] == 0.5
    assert english["faithfulness_partially_half"] == 0.625
    assert english["not_supported_claims"] == [
        {"claim_id": "p4", "claim": "Claim p4.", "note": "wrong name"}
    ]
    assert montenegrin["faithfulness"] == 0.5
    assert montenegrin["faithfulness_partially_half"] == 0.75
    assert result["all"]["claims"] == 6
    assert result["all"]["faithfulness"] == 0.5
    assert result["by_language"]["cnr"]["claims"] == 2


def test_score_refuses_empty_labels_and_lists_their_claims(tmp_path: Path) -> None:
    path = tmp_path / "claims.xlsx"
    write_labelled(
        path,
        [
            ("p1", "The Prince", "en", "supported"),
            ("p2", "The Prince", "en", None),
            ("p3", "The Prince", "en", "  "),
        ],
    )

    with pytest.raises(faithfulness.EvalError, match="2 claims have no label: p2, p3"):
        faithfulness.read_labels(path)


def test_score_refuses_an_unknown_label(tmp_path: Path) -> None:
    path = tmp_path / "claims.xlsx"
    write_labelled(path, [("p1", "The Prince", "en", "maybe")])

    with pytest.raises(faithfulness.EvalError, match="p1 \\('maybe'\\)"):
        faithfulness.read_labels(path)


def test_exported_claims_xlsx_has_empty_labels_a_drop_down_and_instructions(
    tmp_path: Path,
) -> None:
    from openpyxl import load_workbook

    claim = faithfulness.Claim(
        "the-prince-en-001", "The Prince", "en", "overview", None, "", "A claim.",
        (("3. Chapter I", "Passage text"),),
    )  # fmt: skip
    path = tmp_path / "claims.xlsx"

    faithfulness.write_claims_xlsx(path, [claim])

    workbook = load_workbook(path)
    sheet = workbook["claims"]
    header = [cell.value for cell in sheet[1]]
    row = dict(zip(header, [cell.value for cell in sheet[2]], strict=True))
    assert header == list(faithfulness.COLUMNS)
    assert row["label"] is None and row["note"] is None
    assert row["passage_1_chapter"] == "3. Chapter I"
    assert row["passage_2_text"] is None
    (validation,) = sheet.data_validations.dataValidation
    assert validation.formula1 == '"supported,partially,not_supported"'
    assert "instructions" in workbook.sheetnames
    with pytest.raises(faithfulness.EvalError, match="1 claims have no label"):
        faithfulness.read_labels(path)
