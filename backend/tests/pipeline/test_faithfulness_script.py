"""scripts/pipeline_faithfulness.py without the network: claims, sample and score (FR-016)."""

import csv
import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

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
        faithfulness.Claim(f"{book}-{language}-{n:03d}", book, language, "chapter", 1, "One", "C.")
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
        numbers = [int(c.claim_id.rsplit("-", 1)[1]) for c in chosen]
        assert numbers == sorted(numbers)  # in the order of the summary


def test_a_group_with_fewer_claims_than_the_sample_is_taken_whole_and_reported() -> None:
    groups = {("A", "en"): make_claims(10, "A", "en"), ("B", "en"): make_claims(30, "B", "en")}

    sample, short = faithfulness.sample_claims(groups, size=25, seed=2026)

    assert [c for c in sample if c.book == "A"] == groups[("A", "en")]
    assert sum(c.book == "B" for c in sample) == 25
    assert short == [("A", "en", 10)]


def test_claims_are_divided_10_calibration_20_both_and_60_for_each_labeller() -> None:
    groups = {
        (book, language): make_claims(25, book, language)
        for book in ("A", "B", "C")
        for language in ("en", "cnr")
    }
    sample = [claim for claims in groups.values() for claim in claims]

    divided = faithfulness.assign_claims(sample, seed=2026)

    assert [c.claim_id for c in divided] == [c.claim_id for c in sample]  # same order
    roles = [c.assigned_to for c in divided]
    assert {role: roles.count(role) for role in set(roles)} == {
        "calibration": 10,
        "both": 20,
        "dino": 60,
        "daris": 60,
    }
    for labeller in ("dino", "daris"):
        own = [c for c in divided if c.assigned_to == labeller]
        for group in groups:  # 10 of every book and language, not all of one language
            assert sum((c.book, c.language) == group for c in own) == 10
        rows = faithfulness.claims_for(labeller, divided)
        assert len(rows) == 90
        assert [c.assigned_to for c in rows[:10]] == ["calibration"] * 10  # calibration first
    assert faithfulness.assign_claims(sample, seed=2026) == divided
    assert faithfulness.assign_claims(sample, seed=1) != divided


def write_labelled(path: Path, rows: list[tuple[str, str, str, str, str | None]]) -> None:
    """A claims_<labeller>.xlsx as a labeller leaves it: (claim_id, assigned_to, book,
    language, label)."""
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet.title = "claims"
    sheet.append(list(faithfulness.COLUMNS))
    for claim_id, assigned_to, book, language, label in rows:
        values = dict.fromkeys(faithfulness.COLUMNS) | {
            "claim_id": claim_id,
            "assigned_to": assigned_to,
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
    path = tmp_path / "claims_dino.xlsx"
    write_labelled(
        path,
        [
            ("p1", "dino", "The Prince", "en", "supported"),
            ("p2", "dino", "The Prince", "en", "supported"),
            ("p3", "dino", "The Prince", "en", "Partially"),  # case and spaces are forgiven
            ("p4", "dino", "The Prince", "en", "not supported"),
            ("p5", "dino", "The Prince", "cnr", "supported"),
            ("p6", "dino", "The Prince", "cnr", "partially"),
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


SHARED = [
    ("c1", "calibration", "The Prince", "en"),
    ("b1", "both", "The Prince", "en"),
    ("b2", "both", "The Prince", "en"),
    ("b3", "both", "The Prince", "cnr"),
    ("b4", "both", "The Prince", "cnr"),
]
# c1 is left empty by both: calibration claims are decided at the joint session.
DINO_LABELS = [None, "supported", "partially", "supported", "not_supported"]
DARIS_LABELS = [None, "supported", "not_supported", "partially", "not_supported"]


def labelled_files(tmp_path: Path) -> dict[str, list[dict[str, Any]]]:
    """Both labellers' files: an unlabelled calibration claim, 4 "both" claims (two
    disagreements, b2 and b3) and one own each."""
    dino, daris = tmp_path / "claims_dino.xlsx", tmp_path / "claims_daris.xlsx"
    write_labelled(
        dino,
        [(*row, label) for row, label in zip(SHARED, DINO_LABELS, strict=True)]
        + [("o1", "dino", "The Prince", "en", "supported")],
    )
    write_labelled(
        daris,
        [(*row, label) for row, label in zip(SHARED, DARIS_LABELS, strict=True)]
        + [("o2", "daris", "The Prince", "en", "partially")],
    )
    return {"dino": faithfulness.read_labels(dino), "daris": faithfulness.read_labels(daris)}


def test_merge_leaves_label_final_empty_for_disagreements_and_calibration(
    tmp_path: Path,
) -> None:
    rows = faithfulness.merge_labels(labelled_files(tmp_path))

    labels = {r["claim_id"]: (r["label_dino"], r["label_daris"], r["label_final"]) for r in rows}
    assert labels == {
        "b1": ("supported", "supported", "supported"),
        "b2": ("partially", "not_supported", ""),
        "b3": ("supported", "partially", ""),
        "b4": ("not_supported", "not_supported", "not_supported"),
        "c1": ("", "", ""),
        "o1": ("supported", "", "supported"),
        "o2": ("", "partially", "partially"),
    }
    by_id = {r["claim_id"]: r for r in rows}
    assert by_id["b2"]["note_daris"] == "wrong name"
    assert by_id["b2"]["assigned_to"] == "both"

    both = faithfulness.agreement(rows)["both"]
    assert (both["claims"], both["agreed"], both["agreement"]) == (4, 2, 0.5)
    # Observed 0.5. Dino: 2 supported, 1 partially, 1 not; Daris: 1, 1, 2. By chance
    # 2/4*1/4 + 1/4*1/4 + 1/4*2/4 = 0.3125, so kappa = (0.5 - 0.3125) / (1 - 0.3125) = 0.2727.
    assert both["cohen_kappa"] == 0.2727
    assert [(d["claim_id"], d["dino"], d["daris"]) for d in both["disagreements"]] == [
        ("b2", "partially", "not_supported"),
        ("b3", "supported", "partially"),
    ]
    calibration = faithfulness.agreement(rows)["calibration"]
    assert (calibration["claims"], calibration["agreement"], calibration["cohen_kappa"]) == (
        0,
        None,
        None,
    )


def test_a_calibration_claim_labelled_alike_by_both_is_still_left_for_the_joint_session(
    tmp_path: Path,
) -> None:
    dino, daris = tmp_path / "claims_dino.xlsx", tmp_path / "claims_daris.xlsx"
    write_labelled(dino, [("c1", "calibration", "The Prince", "en", "supported")])
    write_labelled(daris, [("c1", "calibration", "The Prince", "en", "supported")])

    (row,) = faithfulness.merge_labels(
        {"dino": faithfulness.read_labels(dino), "daris": faithfulness.read_labels(daris)}
    )

    assert (row["label_dino"], row["label_daris"], row["label_final"]) == (
        "supported",
        "supported",
        "",
    )


def test_score_refuses_an_empty_label_final(tmp_path: Path) -> None:
    rows = faithfulness.merge_labels(labelled_files(tmp_path))
    faithfulness.write_labels_csv(tmp_path / "labels.csv", rows)

    with pytest.raises(
        faithfulness.EvalError, match="labels.csv: 3 claims have no label_final: b2, b3, c1"
    ):
        faithfulness.read_labels_csv(tmp_path / "labels.csv")


def fill_label_final(path: Path, finals: dict[str, str], *, delimiter: str = ",") -> None:
    """labels.csv after the joint check, as Excel may save it (here with `delimiter`)."""
    with path.open(encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file))
    for row in rows:
        row["label_final"] = finals.get(row["claim_id"], row["label_final"])
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]), delimiter=delimiter)
        writer.writeheader()
        writer.writerows(rows)


@pytest.mark.parametrize("delimiter", [",", ";"])
def test_score_uses_label_final_and_the_stricter_label_as_a_lower_bound(
    tmp_path: Path, delimiter: str
) -> None:
    faithfulness.write_labels_csv(
        tmp_path / "labels.csv", faithfulness.merge_labels(labelled_files(tmp_path))
    )
    # After the joint check: c1 is supported, b2 partially, b3 supported.
    fill_label_final(
        tmp_path / "labels.csv",
        {"c1": "supported", "b2": "Partially", "b3": "supported"},
        delimiter=delimiter,
    )

    assert faithfulness.main(["score", "--claims-dir", str(tmp_path)]) == 0

    result = json.loads((tmp_path / "results.json").read_text(encoding="utf-8"))
    final, stricter = result["all"], result["stricter_label"]["all"]
    # Final: c1 b1 b3 o1 supported, b2 o2 partially, b4 not supported.
    assert (final["claims"], final["supported"], final["partially"]) == (7, 4, 2)
    assert final["faithfulness"] == round(4 / 7, 4)
    # Stricter: b2 not supported, b3 partially; c1, labelled by nobody alone, keeps label_final.
    assert (stricter["supported"], stricter["partially"], stricter["not_supported"]) == (3, 2, 2)
    assert stricter["faithfulness"] == round(3 / 7, 4)
    assert "not_supported_claims" not in stricter
    assert [c["claim_id"] for c in final["not_supported_claims"]] == ["b4"]
    assert result["agreement"]["both"]["cohen_kappa"] == 0.2727


def test_merge_does_not_overwrite_labels_csv_without_force(tmp_path: Path) -> None:
    labelled_files(tmp_path)
    (tmp_path / "labels.csv").write_text("label_final written by hand", encoding="utf-8")

    assert faithfulness.main(["merge", "--claims-dir", str(tmp_path)]) == 1
    assert (tmp_path / "labels.csv").read_text(encoding="utf-8") == "label_final written by hand"
    assert faithfulness.main(["merge", "--claims-dir", str(tmp_path), "--force"]) == 0
    rows = list(csv.DictReader((tmp_path / "labels.csv").open(encoding="utf-8-sig")))
    assert len(rows) == 7


def test_a_shared_claim_missing_from_one_file_is_an_error(tmp_path: Path) -> None:
    dino, daris = tmp_path / "claims_dino.xlsx", tmp_path / "claims_daris.xlsx"
    write_labelled(dino, [("b1", "both", "The Prince", "en", "supported")])
    write_labelled(daris, [("o1", "daris", "The Prince", "en", "supported")])

    with pytest.raises(faithfulness.EvalError, match="b1 \\(both\\) is only in one file"):
        faithfulness.merge_labels(
            {"dino": faithfulness.read_labels(dino), "daris": faithfulness.read_labels(daris)}
        )


def test_cohen_kappa_is_undefined_when_both_use_one_label() -> None:
    assert faithfulness.cohen_kappa([("supported", "supported")] * 3) is None
    assert faithfulness.cohen_kappa([]) is None
    pairs = [("supported", "supported"), ("not_supported", "not_supported")]
    assert faithfulness.cohen_kappa(pairs) == 1.0


def test_score_refuses_empty_labels_and_lists_their_claims(tmp_path: Path) -> None:
    path = tmp_path / "claims_daris.xlsx"
    write_labelled(
        path,
        [
            ("p1", "daris", "The Prince", "en", "supported"),
            ("p2", "daris", "The Prince", "en", None),
            ("p3", "daris", "The Prince", "en", "  "),
        ],
    )

    with pytest.raises(
        faithfulness.EvalError, match="claims_daris.xlsx: 2 claims have no label: p2, p3"
    ):
        faithfulness.read_labels(path)


def test_score_refuses_an_unknown_label(tmp_path: Path) -> None:
    path = tmp_path / "claims_dino.xlsx"
    write_labelled(path, [("p1", "dino", "The Prince", "en", "maybe")])

    with pytest.raises(faithfulness.EvalError, match="p1 \\('maybe'\\)"):
        faithfulness.read_labels(path)


def test_exported_files_have_empty_labels_a_drop_down_instructions_and_the_csv(
    tmp_path: Path,
) -> None:
    from openpyxl import load_workbook

    claims = [
        faithfulness.Claim(
            "the-prince-en-001", "The Prince", "en", "overview", None, "", "A claim.",
            "dino", (("3. Chapter I", "Passage text"),),
        ),
        faithfulness.Claim(
            "the-prince-en-002", "The Prince", "en", "chapter", 3, "Chapter I", "Čast.",
            "calibration",
        ),
        faithfulness.Claim(
            "the-prince-en-003", "The Prince", "en", "chapter", 3, "Chapter I", "Other.",
            "daris",
        ),
    ]  # fmt: skip
    path = tmp_path / "claims_dino.xlsx"

    faithfulness.write_claims_xlsx(path, claims, "dino")
    faithfulness.write_claims_csv(tmp_path / "claims.csv", claims)

    workbook = load_workbook(path)
    sheet = workbook["claims"]
    header = [cell.value for cell in sheet[1]]
    rows = [dict(zip(header, [c.value for c in row], strict=True)) for row in sheet.iter_rows(2)]
    assert header == list(faithfulness.COLUMNS)
    assert [r["claim_id"] for r in rows] == ["the-prince-en-002", "the-prince-en-001"]
    assert rows[1]["label"] is None and rows[1]["note"] is None
    assert rows[1]["passage_1_chapter"] == "3. Chapter I"
    assert rows[1]["passage_2_text"] is None
    (validation,) = sheet.data_validations.dataValidation
    assert validation.formula1 == '"supported,partially,not_supported"'
    assert "instructions" in workbook.sheetnames
    # The empty calibration claim is allowed (decided together), the empty own one is not.
    with pytest.raises(faithfulness.EvalError, match="1 claims have no label: the-prince-en-001"):
        faithfulness.read_labels(path)

    with (tmp_path / "claims.csv").open(encoding="utf-8-sig", newline="") as file:
        csv_rows = list(csv.DictReader(file))
    assert [r["assigned_to"] for r in csv_rows] == ["dino", "calibration", "daris"]
    assert csv_rows[1]["claim"] == "Čast."
    assert list(csv_rows[0]) == list(faithfulness.CSV_COLUMNS)
