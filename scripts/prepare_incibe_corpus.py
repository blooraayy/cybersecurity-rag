"""Build a balanced, one-language-per-CVE corpus with near-duplicate filtering."""
import json
import math
import random
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SOURCE = PROJECT_ROOT / "data" / "raw" / "resultados.json"
CORPUS = PROJECT_ROOT / "data" / "processed" / "corpus_incibe_filtrado.jsonl"
REPORT = PROJECT_ROOT / "reports" / "incibe_corpus_report.json"
SEED = 20261118
LANGUAGES = ("en", "es")
CANDIDATES_PER_LANGUAGE = 35_000
TARGET_PER_LANGUAGE = 25_000
SHINGLE_SIZE = 5
JACCARD_THRESHOLD = 0.90
INCIBE_BASE = "https://www.incibe.es/incibe-cert/alerta-temprana/vulnerabilidades/"

# Keep these examples in the final corpus so the proposal's golden questions
# remain answerable. Every other paired CVE receives a seeded random language.
PINNED_LANGUAGES = {
    "CVE-2022-20104": "es",
    "CVE-2006-3952": "en",
    "CVE-2022-45711": "en",
    "CVE-2023-5961": "es",
    "CVE-2022-28915": "en",
    "CVE-2014-4060": "es",
}
TOKEN_RE = re.compile(r"\w+", re.UNICODE)


def normalized_tokens(text):
    value = unicodedata.normalize("NFKD", text.casefold())
    value = "".join(char for char in value if not unicodedata.combining(char))
    return TOKEN_RE.findall(value)


def make_record(cve_id, language, english, spanish, spanish_title):
    url = INCIBE_BASE + cve_id.lower()
    if language == "en":
        text, title = f"{cve_id}. {english}", cve_id
    else:
        text = f"{spanish_title} ({cve_id}). {spanish}" if spanish_title else f"{cve_id}. {spanish}"
        title = spanish_title or cve_id
    return {
        "text": text,
        "language": language,
        "cve_id": cve_id,
        "title": title,
        "source_name": "INCIBE / NVD",
        "source_url": url,
    }


def sample_candidates():
    rng = random.Random(SEED)
    pinned = {}
    pinned_counts = Counter(PINNED_LANGUAGES.values())
    capacities = {
        language: CANDIDATES_PER_LANGUAGE - pinned_counts[language]
        for language in LANGUAGES
    }
    reservoirs = {language: [] for language in LANGUAGES}
    seen_by_language = Counter()
    seen_cves = set()
    paired = incomplete = duplicates = rows = 0

    with SOURCE.open("rb") as stream:
        for raw in stream:
            if not raw.strip():
                continue
            row = json.loads(raw.decode("utf-8"))
            rows += 1
            cve_id = str(row.get("cveId") or "").strip().upper()
            if not cve_id:
                continue
            if cve_id in seen_cves:
                duplicates += 1
                continue
            seen_cves.add(cve_id)
            descriptions = row.get("descriptions") or []
            if len(descriptions) < 2:
                incomplete += 1
                continue
            english = str(descriptions[0].get("value", "")).strip()
            spanish = str(descriptions[1].get("value", "")).strip()
            if not english or not spanish:
                incomplete += 1
                continue
            paired += 1
            spanish_title = str(
                ((row.get("datos_segunda_coleccion") or [{}])[0].get("translationTitle") or "")
            ).strip()

            pinned_language = PINNED_LANGUAGES.get(cve_id)
            if pinned_language:
                pinned[cve_id] = make_record(cve_id, pinned_language, english, spanish, spanish_title)
                continue

            language = rng.choice(LANGUAGES)
            seen_by_language[language] += 1
            capacity = capacities[language]
            record = make_record(cve_id, language, english, spanish, spanish_title)
            reservoir = reservoirs[language]
            if len(reservoir) < capacity:
                reservoir.append(record)
            else:
                replacement = rng.randrange(seen_by_language[language])
                if replacement < capacity:
                    reservoir[replacement] = record

    missing_pins = sorted(set(PINNED_LANGUAGES) - set(pinned))
    if missing_pins:
        raise RuntimeError(f"Pinned CVEs were missing or incomplete in the source: {missing_pins}")

    candidates = {}
    for language in LANGUAGES:
        if len(reservoirs[language]) != capacities[language]:
            raise RuntimeError(
                f"Not enough candidates for {language}: {len(reservoirs[language])} "
                f"of {capacities[language]} needed."
            )
        language_pins = [pinned[cve] for cve, lang in PINNED_LANGUAGES.items() if lang == language]
        rng.shuffle(reservoirs[language])
        candidates[language] = language_pins + reservoirs[language]

    return candidates, {
        "records_read": rows,
        "unique_cves": len(seen_cves),
        "duplicate_cve_rows": duplicates,
        "paired_bilingual_cves": paired,
        "missing_or_incomplete_pairs": incomplete,
    }


def deduplicate_language(records, language):
    """Greedily retain records whose five-word-shingle Jaccard is below threshold."""
    exact_seen = set()
    unique_records = []
    exact_removed = 0
    for record in records:
        normalized_text = " ".join(normalized_tokens(record["text"]))
        if normalized_text in exact_seen:
            exact_removed += 1
            continue
        exact_seen.add(normalized_text)
        unique_records.append(record)

    entries = []
    document_frequency = Counter()
    for record in unique_records:
        words = normalized_tokens(record["text"])
        shingles = {
            hash(tuple(words[index:index + SHINGLE_SIZE]))
            for index in range(max(0, len(words) - SHINGLE_SIZE + 1))
        }
        entries.append((record, shingles))
        document_frequency.update(shingles)

    postings = defaultdict(list)
    retained_indices = []
    duplicate_examples = []
    near_removed = 0

    for index, (record, shingles) in enumerate(entries):
        if not shingles:
            retained_indices.append(index)
            continue

        ordered = sorted(shingles, key=lambda shingle: (document_frequency[shingle], shingle))
        prefix_length = len(shingles) - math.ceil(JACCARD_THRESHOLD * len(shingles) - 1e-12) + 1
        prefix = ordered[:max(1, prefix_length)]
        candidates = set()
        for shingle in prefix:
            candidates.update(postings[shingle])

        duplicate_of = None
        for previous_index in candidates:
            previous = entries[previous_index][1]
            smaller, larger = (shingles, previous) if len(shingles) <= len(previous) else (previous, shingles)
            if len(smaller) / len(larger) < JACCARD_THRESHOLD:
                continue
            intersection = sum(1 for shingle in smaller if shingle in larger)
            similarity = intersection / (len(shingles) + len(previous) - intersection)
            if similarity >= JACCARD_THRESHOLD:
                duplicate_of = (previous_index, similarity)
                break

        if duplicate_of:
            near_removed += 1
            previous_index, similarity = duplicate_of
            if len(duplicate_examples) < 10:
                duplicate_examples.append({
                    "language": language,
                    "similarity": round(similarity, 4),
                    "kept_cve_id": entries[previous_index][0]["cve_id"],
                    "removed_cve_id": record["cve_id"],
                    "kept_text": entries[previous_index][0]["text"][:240],
                    "removed_text": record["text"][:240],
                })
            continue

        retained_indices.append(index)
        for shingle in prefix:
            postings[shingle].append(index)

    return [entries[index][0] for index in retained_indices], {
        "candidate_documents": len(records),
        "exact_duplicates_removed": exact_removed,
        "near_duplicates_removed": near_removed,
        "documents_after_filter": len(retained_indices),
        "duplicate_examples": duplicate_examples,
    }


def main():
    candidates, source_stats = sample_candidates()
    selected = {}
    filter_stats = {}
    for language in LANGUAGES:
        kept, stats = deduplicate_language(candidates[language], language)
        if len(kept) < TARGET_PER_LANGUAGE:
            raise RuntimeError(
                f"Near-duplicate filtering left only {len(kept)} {language} documents; "
                f"need {TARGET_PER_LANGUAGE}. Increase CANDIDATES_PER_LANGUAGE and rerun."
            )
        selected[language] = kept[:TARGET_PER_LANGUAGE]
        filter_stats[language] = stats

    selected_cves = [record["cve_id"] for docs in selected.values() for record in docs]
    if len(selected_cves) != len(set(selected_cves)):
        raise RuntimeError("The final corpus contains a CVE in more than one language.")
    missing_pins = sorted(set(PINNED_LANGUAGES) - set(selected_cves))
    if missing_pins:
        raise RuntimeError(f"Golden-set CVEs did not survive filtering: {missing_pins}")

    CORPUS.parent.mkdir(parents=True, exist_ok=True)
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    with CORPUS.open("w", encoding="utf-8", newline="\n") as out:
        for language in LANGUAGES:
            for record in selected[language]:
                out.write(json.dumps(record, ensure_ascii=False) + "\n")

    report = {
        **source_stats,
        "seed": SEED,
        "candidate_documents_per_language": CANDIDATES_PER_LANGUAGE,
        "target_documents_per_language": TARGET_PER_LANGUAGE,
        "target_documents_total": TARGET_PER_LANGUAGE * len(LANGUAGES),
        "language_assignment": "one seeded random language per CVE; golden-set CVEs pinned",
        "near_duplicate_method": {
            "shingle_size_words": SHINGLE_SIZE,
            "similarity": "Jaccard",
            "threshold": JACCARD_THRESHOLD,
            "scope": "within each language, among the balanced candidate pool",
            "policy": "keep the first candidate; discard later candidates at or above threshold",
        },
        "filter_stats_by_language": filter_stats,
        "final_documents_by_language": {language: len(selected[language]) for language in LANGUAGES},
        "final_documents": sum(map(len, selected.values())),
        "pinned_golden_cves": PINNED_LANGUAGES,
        "corpus_file": str(CORPUS.resolve()),
        "report_file": str(REPORT.resolve()),
    }
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "source_stats": source_stats,
        "candidate_documents_per_language": CANDIDATES_PER_LANGUAGE,
        "filter_stats_by_language": {
            language: {key: value for key, value in stats.items() if key != "duplicate_examples"}
            for language, stats in filter_stats.items()
        },
        "final_documents_by_language": report["final_documents_by_language"],
        "corpus_file": str(CORPUS.resolve()),
        "report_file": str(REPORT.resolve()),
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
