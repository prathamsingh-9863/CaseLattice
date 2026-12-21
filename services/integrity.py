"""Evidence hashing and managed copy storage."""
import hashlib
import hmac
import shutil
from pathlib import Path
from config import EVIDENCE_DIR


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def store_evidence(source: Path, evidence_id: str, storage_dir: Path | None = None) -> tuple[Path, str, int]:
    source = Path(source)
    if not source.is_file():
        raise FileNotFoundError("The selected evidence file could not be found.")
    root = Path(storage_dir) if storage_dir is not None else EVIDENCE_DIR
    destination_dir = (root / evidence_id).resolve()
    if not destination_dir.is_relative_to(root.resolve()):
        raise ValueError("Invalid evidence storage identifier.")
    destination_dir.mkdir(parents=True, exist_ok=True)
    safe_name = Path(source.name).name
    destination = (destination_dir / safe_name).resolve()
    if not destination.is_relative_to(destination_dir):
        raise ValueError("Invalid evidence filename.")
    if destination.exists():
        destination = destination_dir / f"{source.stem}-{evidence_id[:8]}{source.suffix}"
    shutil.copy2(source, destination)
    return destination, sha256_file(destination), destination.stat().st_size


def verify_file(path: str, expected_hash: str | None, base_dir: Path | None = None) -> str:
    if not path:
        return "FILE NOT FOUND"
    file_path = Path(path).resolve()
    root = (Path(base_dir) if base_dir is not None else EVIDENCE_DIR).resolve()
    if not file_path.is_relative_to(root):
        return "INVALID STORAGE PATH"
    if not file_path.is_file():
        return "FILE NOT FOUND"
    if not expected_hash:
        return "INTEGRITY MISMATCH"
    return "INTEGRITY VERIFIED" if hmac.compare_digest(sha256_file(file_path), expected_hash) else "INTEGRITY MISMATCH"
