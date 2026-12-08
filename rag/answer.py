from __future__ import annotations

import re

import requests

from .config import setting
from .retrieval import retrieve


CITATION_RE = re.compile(r"\[(CVE-\d{4}-\d+)\]", re.I)


def validate_citations(answer_text: str, retrieved: list[dict]) -> dict:
    allowed = {str(item["cve_id"]).upper() for item in retrieved}
    cited = {value.upper() for value in CITATION_RE.findall(answer_text)}
    unknown = sorted(cited - allowed)
    missing = not cited
    return {
        "valid": bool(cited) and not unknown,
        "missing_citations": missing,
        "unknown_citations": unknown,
        "cited_cve_ids": sorted(cited),
        "available_cve_ids": sorted(allowed),
    }


def answer(query: str, mode: str = "hybrid", k: int = 5, filters: dict | None = None) -> dict:
    hits = retrieve(query, mode=mode, k=k, filters=filters)
    if not hits:
        return {"answer": "No se encontraron documentos que cumplan los filtros.", "sources": [], "citation_check": {"valid": False, "missing_citations": True, "unknown_citations": [], "cited_cve_ids": [], "available_cve_ids": []}}

    model = setting("OLLAMA_MODEL", required=True)
    base_url = setting("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/")
    context_parts = []
    for hit in hits:
        context_parts.append(
            f"[{hit['cve_id']}] language={hit['language']} title={hit.get('title') or ''}\n"
            f"affected_system={hit.get('affected_system_label') or ''}\n"
            f"source={hit.get('source_url') or ''}\n{hit['content']}"
        )
    system = (
        "Answer only from the supplied CVE records. Respond in the language of the question. "
        "Cite every factual claim with the record identifier in brackets exactly as shown, for example [CVE-2023-1234]. "
        "Never invent a CVE identifier or claim. If the context does not support an answer, say so. "
        "Keep the answer concise (at most three sentences) and do not include reasoning."
    )
    response = requests.post(
        f"{base_url}/api/chat",
        json={
            "model": model,
            "stream": False,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": f"Question: {query}\n\nCVE records:\n" + "\n\n".join(context_parts)},
            ],
            "think": False,
            "options": {"temperature": 0, "num_predict": 256},
        },
        timeout=180,
    )
    response.raise_for_status()
    answer_text = response.json()["message"]["content"].strip()
    citation_check = validate_citations(answer_text, hits)
    sources = [
        {"cve_id": hit["cve_id"], "title": hit.get("title"), "language": hit["language"], "url": hit.get("source_url")}
        for hit in hits if hit["cve_id"] in citation_check["cited_cve_ids"]
    ]
    return {"answer": answer_text, "sources": sources, "retrieved": hits, "citation_check": citation_check}
