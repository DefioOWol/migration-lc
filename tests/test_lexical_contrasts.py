import csv
import json
import math
from collections import Counter
from pathlib import Path
from typing import Any

import pytest

from src.agents.experiment_registry import run_experiment
from src.agents.lexical_contrasts import _rank


def test_prevalence_not_raw_counts():
    counts = [
        Counter(rent=60, same=20, rare=1, train=40, bus=40),
        Counter(rent=30, same=40),
    ]

    terms = _rank(counts, [100, 200], 2, 10)
    assert [t["term"] for t in terms if t["term"] != "rent"] == ["bus", "train"]
    assert all(math.isfinite(t["score"]) for t in terms)

    rent = next(t for t in terms if t["term"] == "rent")
    assert rent["delta_pp"] == pytest.approx(45)
    assert rent["side"] == "A"

    reverse = _rank(counts[::-1], [200, 100], 2, 10)
    other = next(t for t in reverse if t["term"] == "rent")
    assert other["side"] == "B"
    assert other["score"] == pytest.approx(-rent["score"])
    assert other["delta_pp"] == pytest.approx(-45)


def _config(root: Path, size: int):
    (root / "config.sample-local.yaml").write_text(f"""input_path: unused.csv
input_paths: [telegram_comments.csv, youtube_comments.csv]
max_rows: 1
chunk_size: {size}
""", encoding="utf-8")


def _csv(root: Path, source: str, comments: list[str]):
    with (root / f"{source}_comments.csv").open(
        "w", newline="", encoding="utf-8"
    ) as handle:
        writer = csv.writer(handle)
        writer.writerow(["datetime", "author", "group", "comment"])
        for text in comments:
            writer.writerow(["2026-12-20 15:30:00", "private_author", "group", text])


def _run(root: Path, **params: Any) -> dict[str, Any]:
    result = run_experiment("lexical_contrasts", workspace=root, params=params)

    summary = json.loads(
        (root / result["summary_path"]).read_text(encoding="utf-8")
    )
    assert summary["status"] == result["status"]
    assert "private_author" not in str(summary)

    with (root / result["terms_path"]).open(encoding="utf-8-sig") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == len(summary["terms"])

    for row, item in zip(rows, summary["terms"]):
        assert (
            row["term"] == item["term"]
            and float(row["delta_pp"]) == item["delta_pp"]
        )
        assert "examples" not in row

    return summary


def test_independent_samples_and_masked_context(tmp_path: Path):
    _config(tmp_path, 19)
    _csv(
        tmp_path,
        "telegram",
        [""]
        + ["Аренда аренда жилья @handle test@mail.ru +7 999 123 45 67"] * 125,
    )
    _csv(tmp_path, "youtube", ["виза срочно"] * 21)

    first = _run(tmp_path, sample_size=20)
    assert first["stats"]["selected"] == [20, 20]
    assert first["stats"]["eligible"] == [125, 21]
    assert first["stats"]["read"] == 147

    items = {item["term"]: item for item in first["terms"]}
    assert items["аренда"]["a"] == 20
    assert items["аренда жилье"]["examples"][1] == []

    examples = items["аренда жилье"]["examples"][0]
    assert len(examples) == 3 and all(x["row"] >= 2 for x in examples)
    assert (
        not any(
            fragment in str(examples)
            for fragment in ["handle", "mail.ru", "999"]
        )
    )

    _config(tmp_path, 100)
    second = _run(tmp_path, sample_size=20)
    assert first["run_id"] != second["run_id"]
    assert first["terms"] == second["terms"]


def test_places_and_boundaries(tmp_path: Path):
    _config(tmp_path, 50)
    _csv(
        tmp_path,
        "telegram",
        ["БАНГКОК Phuket", "ни одного места"]
        + ["Жилье BKK метро https://example.org рынок и сад, парк"] * 21
        + ["Пхукет теплое море"] * 20,
    )

    result = _run(tmp_path, mode="places", top_n=30)
    assert result["stats"]["both"] == 1
    assert result["stats"]["eligible"] == [21, 20]

    terms = {item["term"] for item in result["terms"]}
    assert terms == {
        "жилье",
        "метро",
        "рынок",
        "сад",
        "парк",
        "теплый",
        "море",
        "теплый море",
    }
    assert _run(tmp_path, mode="places", min_df=100)["status"] == "empty"

    with pytest.raises(FileNotFoundError, match="youtube"):
        _run(tmp_path)


def test_empty_source_has_no_ranking(tmp_path: Path):
    _config(tmp_path, 20)
    _csv(tmp_path, "telegram", ["комментарий"] * 20)
    _csv(tmp_path, "youtube", [])
    result = _run(tmp_path)
    assert result["status"] == "insufficient" and result["terms"] == []
