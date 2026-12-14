"""Regression tests for dataset integrity verification."""

import hashlib
import json

from qr.verify_data import verify_dataset


def create_test_dataset(tmp_path):
    """Create a temporary synthetic dataset."""

    data_dir = tmp_path / "data"
    data_dir.mkdir()

    document = data_dir / "sample.txt"

    content = b"Original procurement document."

    document.write_bytes(content)

    manifest = {
        "sample.txt": hashlib.sha256(
            content
        ).hexdigest()
    }

    (data_dir / "SHA256SUMS.json").write_text(
        json.dumps(manifest),
        encoding="utf-8",
    )

    return data_dir, document


def test_valid_dataset(tmp_path):

    data_dir, _ = create_test_dataset(tmp_path)

    result = verify_dataset(data_dir)

    assert result["passed"] is True
    assert result["verified_files"] == 1


def test_modified_file(tmp_path):

    data_dir, document = create_test_dataset(
        tmp_path
    )

    document.write_text(
        "Modified document.",
        encoding="utf-8",
    )

    result = verify_dataset(data_dir)

    assert result["passed"] is False
    assert len(result["modified_files"]) == 1


def test_missing_file(tmp_path):

    data_dir, document = create_test_dataset(
        tmp_path
    )

    document.unlink()

    result = verify_dataset(data_dir)

    assert result["passed"] is False
    assert result["missing_files"] == [
        "sample.txt"
    ]


def test_unexpected_file(tmp_path):

    data_dir, _ = create_test_dataset(tmp_path)

    (data_dir / "unexpected.txt").write_text(
        "Unexpected evidence.",
        encoding="utf-8",
    )

    result = verify_dataset(data_dir)

    assert result["passed"] is False
    assert result["unexpected_files"] == [
        "unexpected.txt"
    ]


def test_invalid_hash(tmp_path):

    data_dir, _ = create_test_dataset(tmp_path)

    manifest_path = data_dir / "SHA256SUMS.json"

    manifest_path.write_text(
        json.dumps({"sample.txt": "invalid-hash"}),
        encoding="utf-8",
    )

    result = verify_dataset(data_dir)

    assert result["passed"] is False
    assert result["invalid_entries"] == [
        "sample.txt"
    ]


def test_path_traversal(tmp_path):

    data_dir, _ = create_test_dataset(tmp_path)

    manifest_path = data_dir / "SHA256SUMS.json"

    manifest_path.write_text(
        json.dumps({
            "../outside.txt": "a" * 64
        }),
        encoding="utf-8",
    )

    result = verify_dataset(data_dir)

    assert result["passed"] is False
    assert "../outside.txt" in result[
        "invalid_entries"
    ]

def create_solicitation_dataset(tmp_path):
    """Create a realistic synthetic solicitation structure."""

    data_dir = tmp_path / "data"

    solicitation = data_dir / "TEST-001"
    attachments = solicitation / "attachments"

    attachments.mkdir(parents=True)

    document = attachments / "requirements.txt"

    content = b"Synthetic procurement requirements."

    document.write_bytes(content)

    notice = solicitation / "notice.json"

    notice.write_text(
        json.dumps({
            "solicitationNumber": "TEST-001",
            "title": "Synthetic procurement notice",
        }),
        encoding="utf-8",
    )

    manifest = {
        "TEST-001/attachments/requirements.txt":
            hashlib.sha256(content).hexdigest()
    }

    (data_dir / "SHA256SUMS.json").write_text(
        json.dumps(manifest),
        encoding="utf-8",
    )

    return data_dir, notice


def test_valid_unchecksummed_notice(tmp_path):
    """An expected notice must not be treated as unexpected."""

    data_dir, _ = create_solicitation_dataset(
        tmp_path
    )

    result = verify_dataset(data_dir)

    assert result["passed"] is True
    assert result["verified_files"] == 1
    assert result["expected_notices"] == 1
    assert result["validated_notices"] == 1
    assert result["unexpected_files"] == []

    assert (
        "TEST-001/notice.json"
        in result["notice_hashes"]
    )


def test_missing_notice(tmp_path):
    """Detect missing solicitation metadata."""

    data_dir, notice = create_solicitation_dataset(
        tmp_path
    )

    notice.unlink()

    result = verify_dataset(data_dir)

    assert result["passed"] is False

    assert result["missing_notices"] == [
        "TEST-001/notice.json"
    ]


def test_invalid_notice_json(tmp_path):
    """Detect malformed notice JSON."""

    data_dir, notice = create_solicitation_dataset(
        tmp_path
    )

    notice.write_text(
        "{invalid JSON",
        encoding="utf-8",
    )

    result = verify_dataset(data_dir)

    assert result["passed"] is False
    assert len(result["invalid_notices"]) == 1


def test_empty_notice(tmp_path):
    """Reject empty notice metadata."""

    data_dir, notice = create_solicitation_dataset(
        tmp_path
    )

    notice.write_text(
        "{}",
        encoding="utf-8",
    )

    result = verify_dataset(data_dir)

    assert result["passed"] is False
    assert len(result["invalid_notices"]) == 1


def test_unexpected_notice(tmp_path):
    """Reject notices outside known solicitation directories."""

    data_dir, _ = create_solicitation_dataset(
        tmp_path
    )

    unknown = data_dir / "UNKNOWN-001"

    unknown.mkdir()

    (unknown / "notice.json").write_text(
        json.dumps({"title": "Unknown notice"}),
        encoding="utf-8",
    )

    result = verify_dataset(data_dir)

    assert result["passed"] is False

    assert result["unexpected_files"] == [
        "UNKNOWN-001/notice.json"
    ]