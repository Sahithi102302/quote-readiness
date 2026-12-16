"""Discover resolution candidates across the assessment dataset."""

import json
import time

from pathlib import Path

from qr.config import load_settings
from qr.index import EvidenceIndex
from qr.resolution import discover_resolution_evidence


def main():

    settings = load_settings()

    index = EvidenceIndex(
        settings.index_path
    )

    solicitation_ids = sorted({
        document["solicitation_id"]
        for document in index.list_documents()
    })

    start = time.perf_counter()

    results = []

    for solicitation_id in solicitation_ids:

        result = discover_resolution_evidence(
            index,
            solicitation_id,
        )

        results.append(result)

        print(json.dumps({
            "solicitation_id": solicitation_id,
            "documents": len(
                result["inspected_sources"]
            ),
            "scanned_blocks": result["scanned_blocks"],
            "candidate_counts": result["candidate_counts"],
        }, indent=2))

    elapsed = round(
        time.perf_counter() - start,
        3,
    )

    output = Path(
        "benchmarks/resolution_discovery.json"
    )

    output.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    output.write_text(
        json.dumps({
            "solicitation_count": len(results),
            "elapsed_seconds": elapsed,
            "results": results,
        }, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    print(json.dumps({
        "solicitations": len(results),
        "total_scanned_blocks": sum(
            result["scanned_blocks"]
            for result in results
        ),
        "elapsed_seconds": elapsed,
        "output": str(output),
    }, indent=2))


if __name__ == "__main__":
    main()