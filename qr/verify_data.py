"""Verify procurement attachments and validate notice metadata."""

import argparse
import hashlib
import json
import re
import sys
import time

from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent


def sha256_file(path: Path) -> str:
    """Calculate SHA-256 using bounded memory."""

    digest = hashlib.sha256()

    with path.open("rb") as file:
        for chunk in iter(
            lambda: file.read(1024 * 1024),
            b"",
        ):
            digest.update(chunk)

    return digest.hexdigest()


def verify_dataset(data_dir: Path) -> dict:
    """Verify attachments and validate associated notices."""

    start = time.perf_counter()

    data_dir = data_dir.resolve()
    manifest_path = data_dir / "SHA256SUMS.json"

    if not manifest_path.is_file():
        raise FileNotFoundError(
            f"Manifest not found: {manifest_path}"
        )

    with manifest_path.open(
        "r", encoding="utf-8-sig"
    ) as file:
        manifest = json.load(file)

    if not isinstance(manifest, dict) or not manifest:
        raise ValueError("Invalid checksum manifest.")

    report = {
        "expected_files": len(manifest),
        "verified_files": 0,
        "missing_files": [],
        "modified_files": [],
        "unexpected_files": [],
        "invalid_entries": [],
        "read_errors": [],
        "expected_notices": 0,
        "validated_notices": 0,
        "missing_notices": [],
        "invalid_notices": [],
        "notice_hashes": {},
    }

    expected_paths = set()
    expected_notice_paths = set()

    # Phase 1: Verify manifest-listed files.
    for relative_path, expected_hash in sorted(
        manifest.items()
    ):

        path = (data_dir / relative_path).resolve()

        if (
            Path(relative_path).is_absolute()
            or not path.is_relative_to(data_dir)
            or not isinstance(expected_hash, str)
            or not re.fullmatch(
                r"[a-fA-F0-9]{64}",
                expected_hash,
            )
        ):
            report["invalid_entries"].append(
                relative_path
            )
            continue

        normalized_path = path.relative_to(
            data_dir
        ).as_posix()

        expected_paths.add(normalized_path)

        # Discover solicitation directories from the
        # original attachment manifest.
        parts = Path(normalized_path).parts

        if len(parts) >= 3 and parts[1] == "attachments":
            expected_notice_paths.add(
                f"{parts[0]}/notice.json"
            )

        if not path.is_file():

            report["missing_files"].append(
                relative_path
            )

            print(f"[MISSING] {relative_path}")
            continue

        try:
            actual_hash = sha256_file(path)

        except OSError as exc:

            report["read_errors"].append({
                "file": relative_path,
                "error": str(exc),
            })

            print(f"[ERROR] {relative_path}")
            continue

        if actual_hash != expected_hash.lower():

            report["modified_files"].append({
                "file": relative_path,
                "expected": expected_hash,
                "actual": actual_hash,
            })

            print(f"[MODIFIED] {relative_path}")

        else:

            report["verified_files"] += 1

            print(f"[PASS] {relative_path}")

    # Phase 2: Validate original notice metadata.
    #
    # Notice files are not covered by the supplied
    # attachment checksum manifest.
    report["expected_notices"] = len(
        expected_notice_paths
    )

    for relative_path in sorted(expected_notice_paths):

        path = data_dir / relative_path

        if not path.resolve().is_relative_to(data_dir):

            report["invalid_notices"].append({
                "file": relative_path,
                "error": "Path outside dataset",
            })

            continue

        if not path.is_file():

            report["missing_notices"].append(
                relative_path
            )

            print(f"[MISSING NOTICE] {relative_path}")
            continue

        try:

            with path.open(
                "r", encoding="utf-8-sig"
            ) as file:
                notice = json.load(file)

            if not isinstance(notice, dict) or not notice:
                raise ValueError(
                    "Notice must be a non-empty JSON object."
                )

            report["notice_hashes"][relative_path] = (
                sha256_file(path)
            )

            report["validated_notices"] += 1

            print(
                f"[NOTICE VALIDATED] {relative_path}"
            )

        except (OSError, ValueError) as exc:

            report["invalid_notices"].append({
                "file": relative_path,
                "error": str(exc),
            })

            print(
                f"[INVALID NOTICE] {relative_path}"
            )

    # Phase 3: Detect genuinely unexpected files.
    excluded = {
        "README.md",
        "SHA256SUMS.json",
    }

    actual_paths = {
        path.relative_to(data_dir).as_posix()
        for path in data_dir.rglob("*")
        if path.is_file()
    }

    report["unexpected_files"] = sorted(
        actual_paths
        - expected_paths
        - expected_notice_paths
        - excluded
    )

    # Phase 4: Determine overall verification status.
    report["passed"] = (
        report["verified_files"]
        == report["expected_files"]
        and report["validated_notices"]
        == report["expected_notices"]
        and not report["missing_files"]
        and not report["modified_files"]
        and not report["unexpected_files"]
        and not report["invalid_entries"]
        and not report["read_errors"]
        and not report["missing_notices"]
        and not report["invalid_notices"]
    )

    report["elapsed_seconds"] = round(
        time.perf_counter() - start,
        3,
    )

    report["notice_integrity_limitation"] = (
        "Notice files are not covered by the supplied "
        "checksum manifest. Their JSON structure was "
        "validated and observed SHA-256 hashes recorded. "
        "These hashes do not independently establish "
        "original-file authenticity."
    )

    return report


def main():

    parser = argparse.ArgumentParser(
        description="Verify procurement dataset integrity."
    )

    parser.add_argument(
        "--data-dir",
        type=Path,
        default=PROJECT_ROOT / "data",
    )

    parser.add_argument(
        "--output",
        type=Path,
        default=(
            PROJECT_ROOT
            / "benchmarks"
            / "data_integrity.json"
        ),
    )

    args = parser.parse_args()

    try:

        report = verify_dataset(args.data_dir)

    except (OSError, ValueError) as exc:

        print(f"Verification failed: {exc}")
        return 1

    args.output.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    args.output.write_text(
        json.dumps(report, indent=2),
        encoding="utf-8",
    )

    print("\n===== DATASET INTEGRITY SUMMARY =====")

    print(
        "Expected manifest files:",
        report["expected_files"],
    )

    print(
        "Checksum-verified files:",
        report["verified_files"],
    )

    print(
        "Expected notice files:",
        report["expected_notices"],
    )

    print(
        "Validated notice files:",
        report["validated_notices"],
    )

    for key in (
        "missing_files",
        "modified_files",
        "unexpected_files",
        "invalid_entries",
        "read_errors",
        "missing_notices",
        "invalid_notices",
    ):

        print(
            key.replace("_", " ").capitalize() + ":",
            len(report[key]),
        )

        if report[key]:
            print(
                json.dumps(report[key], indent=2)
            )

    print(
        "Elapsed seconds:",
        report["elapsed_seconds"],
    )

    print(
        "Overall result:",
        "PASS" if report["passed"] else "FAIL",
    )

    print(
        "\nNote:",
        report["notice_integrity_limitation"],
    )

    print(f"\nReport saved to: {args.output}")

    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())