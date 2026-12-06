"""Export the Bronze JSONL archive to a compressed tarball outside the repo."""
import argparse
import tarfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BRONZE_DIR = ROOT / "data" / "bronze"


def default_output_path(now=None):
    timestamp = now or datetime.now(timezone.utc)
    return (
        Path.home()
        / f"tanger-med-bronze-{timestamp.strftime('%Y%m%dT%H%M%SZ')}.tar.gz"
    )


def export_bronze(output_path, bronze_dir=BRONZE_DIR, repo_root=ROOT):
    output_path = Path(output_path).expanduser().resolve()
    bronze_dir = Path(bronze_dir).resolve()
    repo_root = Path(repo_root).resolve()

    try:
        bronze_dir.relative_to(repo_root)
    except ValueError as exc:
        raise ValueError("Bronze source directory must be inside the repository.") from exc

    try:
        output_path.relative_to(repo_root)
    except ValueError:
        pass
    else:
        raise ValueError("Archive output must be outside the repository.")

    bronze_files = sorted(bronze_dir.rglob("events.jsonl"))
    if not bronze_files:
        raise FileNotFoundError(f"No Bronze JSONL files found in {bronze_dir}.")
    for path in bronze_files:
        try:
            path.resolve().relative_to(bronze_dir)
        except ValueError as exc:
            raise ValueError(
                f"Bronze file resolves outside the Bronze directory: {path}"
            ) from exc
    if output_path.exists():
        raise FileExistsError(f"Archive already exists: {output_path}")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(output_path, mode="w:gz") as archive:
        for path in bronze_files:
            archive.add(path, arcname=path.relative_to(repo_root))
    return output_path, len(bronze_files)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Export Bronze JSONL files to a compressed archive outside the repo."
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=default_output_path(),
        help="Archive path outside the repository (default: a timestamped file in the home directory).",
    )
    args = parser.parse_args(argv)
    output_path, file_count = export_bronze(args.output)
    print(f"Exported {file_count} Bronze file(s) to {output_path}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
