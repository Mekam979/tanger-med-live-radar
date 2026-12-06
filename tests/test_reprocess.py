import subprocess

import pytest

from consumer import reprocess


def create_bronze_partition(root, date, hour):
    partition_dir = root / f"date={date}" / f"hour={hour}"
    partition_dir.mkdir(parents=True)
    (partition_dir / "events.jsonl").write_text("{}\n", encoding="utf-8")


def test_discover_partitions_filters_inclusive_utc_range(tmp_path):
    bronze_dir = tmp_path / "bronze"
    create_bronze_partition(bronze_dir, "2026-12-05", "22")
    create_bronze_partition(bronze_dir, "2026-12-05", "23")
    create_bronze_partition(bronze_dir, "2026-12-06", "00")
    create_bronze_partition(bronze_dir, "2026-12-06", "01")

    start, end = reprocess.parse_args(
        [
            "--start-date",
            "2026-12-05",
            "--start-hour",
            "23",
            "--end-date",
            "2026-12-06",
            "--end-hour",
            "00",
        ]
    )

    partitions = reprocess.discover_partitions(start, end, bronze_dir)

    assert [(partition.date, partition.hour) for partition in partitions] == [
        ("2026-12-05", "23"),
        ("2026-12-06", "00"),
    ]


def test_reprocess_runs_all_stages_then_one_global_gold_refresh(
    tmp_path, monkeypatch, capsys
):
    bronze_dir = tmp_path / "bronze"
    create_bronze_partition(bronze_dir, "2026-12-05", "19")
    create_bronze_partition(bronze_dir, "2026-12-05", "20")
    calls = []
    monkeypatch.setattr(reprocess, "BRONZE_DIR", bronze_dir)
    monkeypatch.setattr(
        reprocess,
        "run_stage",
        lambda stage, script, partition=None: calls.append(
            (script, partition.date if partition else None)
        ),
    )

    result = reprocess.main(
        [
            "--start-date",
            "2026-12-05",
            "--start-hour",
            "19",
            "--end-date",
            "2026-12-05",
            "--end-hour",
            "20",
        ]
    )

    assert result == 0
    assert calls == [
        ("validate.py", "2026-12-05"),
        ("record_metrics.py", "2026-12-05"),
        ("load_silver.py", "2026-12-05"),
        ("transform.py", "2026-12-05"),
        ("validate.py", "2026-12-05"),
        ("record_metrics.py", "2026-12-05"),
        ("load_silver.py", "2026-12-05"),
        ("transform.py", "2026-12-05"),
        ("gold.py", None),
    ]
    assert "Progress: 2/2 partitions" in capsys.readouterr().out


def test_reprocess_reports_child_command_failure(monkeypatch, tmp_path):
    monkeypatch.setattr(reprocess, "ROOT", tmp_path)
    monkeypatch.setattr(
        reprocess.subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess(
            args[0], 1, stdout="stage failed", stderr=""
        ),
    )

    with pytest.raises(RuntimeError, match="exit code 1"):
        reprocess.run_stage("load_silver", "load_silver.py")
