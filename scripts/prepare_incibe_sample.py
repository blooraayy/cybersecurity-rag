"""Count the INCIBE JSONL dump and create a balanced, exclusive-language sample."""
import json
import random
from collections import Counter
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SOURCE = PROJECT_ROOT / "data" / "raw" / "resultados.json"
SAMPLE = PROJECT_ROOT / "data" / "sample" / "muestra_incibe.jsonl"
REPORT = PROJECT_ROOT / "reports" / "incibe_dataset_report.json"
SEED = 20261111
CVES_TO_SAMPLE = 200
SAMPLE_PER_LANGUAGE = CVES_TO_SAMPLE // 2
INCIBE_BASE = "https://www.incibe.es/incibe-cert/alerta-temprana/vulnerabilidades/"

def main():
    rng = random.Random(SEED)
    seen = set()
    reservoir = []
    top_keys = Counter()
    paired = missing_pair = duplicates = rows = 0
    chars_en = chars_es = 0
    langs_per_row = Counter()

    with SOURCE.open("rb") as stream:
        for raw in stream:
            if not raw.strip():
                continue
            row = json.loads(raw.decode("utf-8"))
            rows += 1
            top_keys.update(row.keys())
            cve_id = row.get("cveId")
            if not cve_id:
                continue
            if cve_id in seen:
                duplicates += 1
                continue
            seen.add(cve_id)
            descriptions = row.get("descriptions") or []
            langs_per_row[len(descriptions)] += 1
            if len(descriptions) < 2:
                missing_pair += 1
                continue
            en = str(descriptions[0].get("value", "")).strip()
            es = str(descriptions[1].get("value", "")).strip()
            if not en or not es:
                missing_pair += 1
                continue
            paired += 1
            chars_en += len(en)
            chars_es += len(es)
            item = {
                "cve_id": cve_id,
                "english": en,
                "spanish": es,
                "spanish_title": str(((row.get("datos_segunda_coleccion") or [{}])[0]
                                       .get("translationTitle") or "")).strip(),
            }
            if len(reservoir) < CVES_TO_SAMPLE:
                reservoir.append(item)
            else:
                j = rng.randrange(paired)
                if j < CVES_TO_SAMPLE:
                    reservoir[j] = item

    # Balance the pilot while ensuring that each CVE appears in only one language.
    rng.shuffle(reservoir)
    assignments = ["en"] * SAMPLE_PER_LANGUAGE + ["es"] * SAMPLE_PER_LANGUAGE
    sample_languages = Counter()
    SAMPLE.parent.mkdir(parents=True, exist_ok=True)
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    with SAMPLE.open("w", encoding="utf-8", newline="\n") as out:
        for item, lang in zip(reservoir, assignments):
            cve = item["cve_id"]
            url = INCIBE_BASE + cve.lower()
            es_title = item["spanish_title"]
            if lang == "en":
                text, title = f"{cve}. {item['english']}", cve
            else:
                text = f"{es_title} ({cve}). {item['spanish']}" if es_title else f"{cve}. {item['spanish']}"
                title = es_title or cve
            record = {
                "text": text,
                "language": lang,
                "cve_id": cve,
                "title": title,
                "source_name": "INCIBE / NVD",
                "source_url": url,
            }
            out.write(json.dumps(record, ensure_ascii=False) + "\n")
            sample_languages[lang] += 1

    report = {
        "source_file": str(SOURCE.resolve()),
        "records_read": rows,
        "unique_cves": len(seen),
        "duplicate_cve_rows": duplicates,
        "paired_bilingual_cves": paired,
        "missing_or_incomplete_pairs": missing_pair,
        "mean_description_chars_en": round(chars_en / paired, 4) if paired else None,
        "mean_description_chars_es": round(chars_es / paired, 4) if paired else None,
        "sample_cves": len(reservoir),
        "sample_documents": len(reservoir),
        "sample_documents_by_language": dict(sample_languages),
        "sample_policy": "one randomly assigned language per CVE; balanced 50:50",
        "candidate_cves_with_a_bilingual_pair": paired,
        "estimated_documents_one_language_per_cve": paired,
        "documents_if_both_languages_were_indexed": 2 * paired,
        "record_keys_frequency": dict(top_keys),
        "description_array_lengths": dict(langs_per_row),
        "sample_file": str(SAMPLE.resolve()),
        "random_seed": SEED,
    }
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
