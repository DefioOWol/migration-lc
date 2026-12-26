from __future__ import annotations

import csv
import json
import math
import random
import re
from collections import Counter
from collections.abc import Generator, Sequence
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal, TypedDict
from uuid import uuid4

from ..config import PipelineConfig
from ..data_loader import _configured_inputs, load_csv
from ..preprocess import preprocess_chunk
from ..toponyms import THAILAND_TOPONYMS


STOP = set("""это как так для что где когда или уже еще чтобы если вот просто
тоже только то на не по из от со до во да нет все вы они мы он она мне ты их
его ее тут там но the an to is it on in of for at you that this and or are be
my we with by from as""".split())

WORD = re.compile(r"\b[a-zа-я]{2,}\b")
CYRILLIC = re.compile(r"^[а-я]+$")
CONTACT = re.compile(
    r"https?://\S+|www\.\S+|\S*@[\w.-]+|(?:\+?\d[() .\-]*){7,}\d|"
    r"\b[\w-]+(?:\.[\w-]+)*\.(?:com|org|net|ru|me|th|io)(?:/\S*)?\b", re.I
)
COLUMNS = [
    "term",
    "kind",
    "side",
    "a",
    "b",
    "n_a",
    "n_b",
    "share_a",
    "share_b",
    "delta_pp",
    "score",
]

SampleRow = tuple[str, int, str]


class SampleStats(TypedDict):
    read: int
    clean: int
    both: int
    eligible: list[int]
    selected: list[int]


class Example(TypedDict):
    source: str
    row: int
    text: str


class Term(TypedDict):
    term: str
    kind: str
    side: str
    a: int
    b: int
    n_a: int
    n_b: int
    share_a: float
    share_b: float
    delta_pp: float
    score: float
    examples: list[list[Example]]


class Summary(TypedDict):
    run_id: str
    created_at: str
    params: dict[str, Any]
    status: str
    labels: list[str]
    stats: SampleStats
    terms: list[Term]


def _place_pattern(place: str) -> re.Pattern[str]:
    aliases = sorted(THAILAND_TOPONYMS[place], key=len, reverse=True)
    return re.compile(
        r"(?<!\w)(?:" + "|".join(re.escape(a.lower()) for a in aliases) + r")(?!\w)"
    )


def _sample(
    root: Path, params: dict[str, Any], places: Sequence[re.Pattern[str]]
) -> tuple[list[list[SampleRow]], SampleStats]:
    path = root / "config.sample-local.yaml"
    if not path.exists():
        path = root / "config.yaml"

    config = PipelineConfig.from_yaml(path)
    sources = (params["source"],) if places else ("telegram", "youtube")

    inputs = []
    for item in _configured_inputs(config):
        if item["source"] not in sources:
            continue

        file = root / item["path"]
        if not file.is_file():
            file = root / "DS" / file.name

        if not file.is_file():
            raise FileNotFoundError(
                f"{item['source']}: check {path.name}"
                f" input_paths: {item['path']}"
            )

        inputs.append({**item, "path": str(file)})

    for source in sources:
        if not any(item["source"] == source for item in inputs):
            raise ValueError(f"Missing {source} in {path.name} input_paths")

    config.input_paths, config.max_rows = inputs, None

    stats = SampleStats(read=0, clean=0, both=0, eligible=[0, 0], selected=[])
    samples = [[], []]
    offsets = Counter()

    rng = [random.Random(f"{params['random_state']}:{side}") for side in range(2)]
    size = params["sample_size"]

    for chunk in load_csv(config):
        if chunk.empty:
            continue

        source = chunk["source"].iloc[0]
        start = offsets[source] + 1
        chunk.index = range(start, start + len(chunk))

        offsets[source] += len(chunk)
        stats["read"] += len(chunk)

        clean = preprocess_chunk(
            chunk,
            config.min_text_length,
            config.anonymization_salt,
            lexical_context=True,
        )
        stats["clean"] += len(clean)

        for row, text in zip(clean["source_row"], clean["clean_text"]):
            side = source == "youtube"
            if places:
                lower = text.lower()

                a, b = (bool(pattern.search(lower)) for pattern in places)
                if a == b:
                    stats["both"] += a
                    continue

                side = b

            stats["eligible"][side] += 1

            sample = samples[side]
            if len(sample) < size:
                sample.append((source, int(row), text))
            else:
                slot = rng[side].randrange(stats["eligible"][side])
                if slot < size:
                    sample[slot] = (source, int(row), text)

    stats["selected"] = list(map(len, samples))
    return samples, stats


_MORPH = None


@lru_cache(maxsize=100000)
def _lemma(word: str) -> str:
    global _MORPH
    if _MORPH is None:
        from pymorphy3 import MorphAnalyzer

        _MORPH = MorphAnalyzer()

    return _MORPH.parse(word)[0].normal_form


def _normalize_word(word: str, lemmatize: bool) -> str:
    value = _lemma(word) if lemmatize and CYRILLIC.fullmatch(word) else word
    return value.replace("ё", "е")


def _occurrences(
    text: str, places: Sequence[re.Pattern[str]], *, lemmatize: bool = False
) -> Generator[tuple[str, int]]:
    value = text.lower()
    for pattern in places:
        value = pattern.sub(lambda m: "|" * len(m[0]), value)
    value = value.replace("ё", "е")

    previous = None
    for match in WORD.finditer(value):
        word = _normalize_word(match[0], lemmatize)
        if word in STOP:
            previous = None
            continue

        yield word, match.start()

        if previous and value[previous[2] : match.start()].isspace():
            yield previous[0] + " " + word, previous[1]

        previous = (word, match.start(), match.end())


def _rank(
    counts: Sequence[Counter[str]],
    sizes: Sequence[int],
    min_df: int,
    top_n: int,
) -> list[Term]:
    left, right = counts
    n_a, n_b = sizes
    groups = [[], []]

    for term in left.keys() | right.keys():
        a, b = left[term], right[term]
        if a + b < min_df or a * n_b == b * n_a:
            continue

        x, y, u, v = a + 0.5, n_a - a + 0.5, b + 0.5, n_b - b + 0.5
        score = math.log(x * v / (y * u)) / math.sqrt(
            1.0 / x + 1.0 / y + 1.0 / u + 1.0 / v
        )

        delta = 100.0 * (a / n_a - b / n_b)
        if score * delta <= 0.0:
            continue

        groups[delta < 0.0].append(
            Term(
                term=term,
                kind="bigram" if " " in term else "word",
                side="A" if delta > 0.0 else "B",
                a=a,
                b=b,
                n_a=n_a,
                n_b=n_b,
                share_a=a / n_a,
                share_b=b / n_b,
                delta_pp=delta,
                score=score,
                examples=[[], []],
            )
        )

    def order(item: Term) -> tuple[float, float, str]:
        return -abs(item["score"]), -abs(item["delta_pp"]), item["term"]

    return [
        item
        for group in groups
        for item in sorted(group, key=order)[:top_n]
    ]


def _compare(
    samples: list[list[SampleRow]],
    places: Sequence[re.Pattern[str]],
    params: dict[str, Any],
) -> list[Term]:
    counts = [Counter(), Counter()]
    lemmatize = params.get("lemmatize", True)

    for side, sample in enumerate(samples):
        for i, (source, row, text) in enumerate(sample):
            text = CONTACT.sub("…", text)
            sample[i] = (source, row, text)
            counts[side].update(
                {
                    term for term, _ in _occurrences(
                        text, places, lemmatize=lemmatize
                    )
                }
            )

    terms = _rank(
        counts, list(map(len, samples)), params["min_df"], params["top_n"]
    )

    for side, sample in enumerate(samples):
        count_key = "a" if side == 0 else "b"
        needed = {
            entry["term"]: entry["examples"][side]
            for entry in terms
            if entry[count_key]
        }

        for source, row, text in sample:
            if not needed:
                break

            seen = set()
            for term, pos in _occurrences(text, places, lemmatize=lemmatize):
                if term not in needed or term in seen:
                    continue

                seen.add(term)
                start = max(0, min(pos - 80, len(text) - 240))
                needed[term].append(
                    Example(
                        source=source, row=row, text=text[start : start + 240]
                    )
                )

                if len(needed[term]) == 3:
                    del needed[term]

    return terms


def _report(summary: Summary) -> str:
    p, s, (a, b) = summary["params"], summary["stats"], summary["labels"]
    ru = p["report_language"] == "ru"
    lemmatize = p.get("lemmatize", True)

    lines = [
        "# Лексические контрасты" if ru else "# Lexical contrasts",
        "",
        f"A: {a} (N={s['selected'][0]}) / B: {b} (N={s['selected'][1]})",
        "",
        f"{p['mode']} · min_df={p['min_df']} · top_n={p['top_n']}"
        f" · seed={p['random_state']} · lemmatize={str(lemmatize).lower()}",
        "",
        (
            f"Прочитано: {s['read']}. После очистки: {s['clean']}. "
            f"Упоминают оба места: {s['both']}."
            if ru
            else f"Rows read: {s['read']}. After cleaning: {s['clean']}. "
            f"Mention both places: {s['both']}."
        ),
        "",
        (
            "A и B показывают долю комментариев с термином (словом или парой слов)."
            " Δ = A − B в процентных пунктах. Термины ранжируются по модулю"
            " стандартизованного логарифма отношения шансов с поправкой 0,5."
            " Оценка не заменяет тест значимости. На результат могут влиять"
            " языки, периоды сбора и повторные комментарии."
            if ru
            else "A and B show the share of comments containing a term (a word or word pair)."
            " Δ = A − B in percentage points. Terms are ranked by absolute standardized"
            " log odds ratio with a 0.5 correction. This score is not a significance test."
            " Language, collection periods and repeated comments can affect the results."
        ),
        "",
    ]
    if summary["status"] == "insufficient":
        lines.append(
            "Нужно хотя бы 20 комментариев с каждой стороны."
            if ru
            else "Need 20 comments per side."
        )
    elif not summary["terms"]:
        lines.append(
            "Нет различий при заданном пороге."
            if ru
            else "No contrasts at this threshold."
        )
    else:
        lines.extend([
            "| Термин | A | B | Δ | Оценка |"
            if ru
            else "| Term | A | B | Δ | Score |",
            "|---|---:|---:|---:|---:|",
        ])
        for t in summary["terms"]:
            lines.append(
                f"| {t['term']} | {t['share_a']:.2%} | {t['share_b']:.2%}"
                f" | {t['delta_pp']:+.2f} | {t['score']:.3f} |"
            )

    return "\n".join(lines) + "\n"


def run_lexical_contrasts(
    workspace: str | Path, params: dict[str, Any]
) -> dict[str, str]:
    root = Path(workspace)
    places, labels = [], ["Telegram", "YouTube"]

    if params["mode"] == "places":
        names = [params["place_a"], params["place_b"]]
        if names[0] == names[1] or any(
            name not in THAILAND_TOPONYMS for name in names
        ):
            raise ValueError("Choose two different dictionary places")

        places = [_place_pattern(name) for name in names]
        labels = [f"{name} ({params['source']})" for name in names]

    samples, stats = _sample(root, params, places)
    insufficient = min(stats["selected"]) < 20

    terms = [] if insufficient else _compare(samples, places, params)
    status = "insufficient" if insufficient else ("ok" if terms else "empty")
    run_id = uuid4().hex

    summary = Summary(
        run_id=run_id,
        created_at=datetime.now(timezone.utc).isoformat(),
        params=params,
        status=status,
        labels=labels,
        stats=stats,
        terms=terms,
    )

    directory = Path("data/output/lexical_contrasts") / run_id
    target = root / directory
    target.mkdir(parents=True)

    with (target / "terms.csv").open(
        "w", encoding="utf-8-sig", newline=""
    ) as handle:
        writer = csv.DictWriter(
            handle, fieldnames=COLUMNS, extrasaction="ignore"
        )
        writer.writeheader()
        writer.writerows(terms)

    (target / "report.md").write_text(_report(summary), encoding="utf-8")

    temp = target / "summary.tmp"
    temp.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    temp.replace(target / "summary.json")

    return dict(
        run_id=run_id,
        status=status,
        summary_path=(directory / "summary.json").as_posix(),
        terms_path=(directory / "terms.csv").as_posix(),
        report_path=(directory / "report.md").as_posix(),
    )
