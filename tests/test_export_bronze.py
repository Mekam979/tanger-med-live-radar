import tarfile

import pytest

from consumer.export_bronze import default_output_path, export_bronze


def write_bronze_file(bronze_dir, date, hour, contents="{}\n"):
    path = (
        bronze_dir
        / f"date={date}"
        / f"hour={hour}"
        / "events.jsonl"
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(contents, encoding="utf-8")
    return path


def test_export_creates_compressed_archive_with_relative_bronze_paths(tmp_path):
    repo_root = tmp_path / "repo"
    bronze_dir = repo_root / "data" / "bronze"
    first = write_bronze_file(bronze_dir, "2026-12-05", "19")
    second = write_bronze_file(bronze_dir, "2026-12-05", "20")
    output = tmp_path / "archives" / "bronze.tar.gz"

    archive_path, file_count = export_bronze(
        output,
        bronze_dir=bronze_dir,
        repo_root=repo_root,
    )

    assert archive_path == output
    assert file_count == 2
    with tarfile.open(output, mode="r:gz") as archive:
        assert archive.getnames() == [
            first.relative_to(repo_root).as_posix(),
            second.relative_to(repo_root).as_posix(),
        ]


def test_export_rejects_output_inside_repository(tmp_path):
    repo_root = tmp_path / "repo"
    bronze_dir = repo_root / "data" / "bronze"
    write_bronze_file(bronze_dir, "2026-12-05", "19")

    with pytest.raises(ValueError, match="outside the repository"):
        export_bronze(
            repo_root / "data" / "bronze.tar.gz",
            bronze_dir=bronze_dir,
            repo_root=repo_root,
        )


def test_export_does_not_overwrite_existing_archive(tmp_path):
    repo_root = tmp_path / "repo"
    bronze_dir = repo_root / "data" / "bronze"
    write_bronze_file(bronze_dir, "2026-12-05", "19")
    output = tmp_path / "bronze.tar.gz"
    output.write_text("existing", encoding="utf-8")

    with pytest.raises(FileExistsError, match="already exists"):
        export_bronze(output, bronze_dir=bronze_dir, repo_root=repo_root)

    assert output.read_text(encoding="utf-8") == "existing"


def test_default_archive_path_is_in_home_folder(tmp_path, monkeypatch):
    monkeypatch.setattr("consumer.export_bronze.Path.home", lambda: tmp_path)

    output = default_output_path()

    assert output.parent == tmp_path
    assert output.name.startswith("tanger-med-bronze-")
    assert output.name.endswith(".tar.gz")
