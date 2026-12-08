from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from rag.config import PROJECT_ROOT, raw_source_path
from rag.metadata import derive_metadata


def main() -> None:
    source = PROJECT_ROOT / "data" / "processed" / "corpus_incibe_filtrado.jsonl"
    output = PROJECT_ROOT / "data" / "processed" / "corpus_incibe_filtrado_enriquecido.jsonl"
    report_path = PROJECT_ROOT / "reports" / "metadata_enrichment.json"
    if not source.exists():
        raise FileNotFoundError(f"Corpus not found: {source}")

    selected = {json.loads(line)["cve_id"] for line in source.open(encoding="utf-8") if line.strip()}
    translation_titles: dict[str, str] = {}
    raw_path = raw_source_path()
    with raw_path.open("rb") as raw:
        for line in raw:
            if not line.strip():
                continue
            row = json.loads(line.decode("utf-8"))
            cve_id = str(row.get("cveId") or "").strip().upper()
            if cve_id not in selected:
                continue
            entries = row.get("datos_segunda_coleccion") or []
            title = str(entries[0].get("translationTitle") or "").strip() if entries else ""
            if title:
                translation_titles[cve_id] = title

    counts = Counter()
    platforms = Counter()
    vendors = Counter()
    vuln_types = Counter()
    languages = Counter()
    output.parent.mkdir(parents=True, exist_ok=True)
    with source.open(encoding="utf-8") as inp, output.open("w", encoding="utf-8", newline="\n") as out:
        for line in inp:
            if not line.strip():
                continue
            row = json.loads(line)
            cve_id = row["cve_id"]
            metadata = derive_metadata(translation_titles.get(cve_id), row.get("text", ""))
            row.update(metadata)
            out.write(json.dumps(row, ensure_ascii=False) + "\n")
            counts["documents"] += 1
            counts["with_affected_system_label"] += metadata["affected_system_label"] is not None
            languages[row.get("language", "unknown")] += 1
            platforms.update(metadata["affected_platforms"])
            vendors.update(metadata["affected_vendors"])
            vuln_types.update(metadata["vulnerability_types"])

    report = {
        "source_corpus": str(source.resolve()),
        "raw_source": str(raw_path.resolve()),
        "output_corpus": str(output.resolve()),
        "documents": counts["documents"],
        "documents_with_affected_system_label": counts["with_affected_system_label"],
        "affected_system_label_coverage_pct": round(100 * counts["with_affected_system_label"] / max(1, counts["documents"]), 2),
        "documents_by_language": dict(languages),
        "affected_platforms_counts": dict(platforms.most_common()),
        "affected_vendor_counts": dict(vendors.most_common()),
        "vulnerability_type_counts": dict(vuln_types.most_common()),
        "derivation_note": "Platforms/vendors are matched against INCIBE translationTitle; vulnerability types use documented bilingual phrase rules. Values are filter aids and require a manual precision sample.",
    }
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
