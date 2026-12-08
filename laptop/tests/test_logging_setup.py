"""Unit tests for idempotent per-case logging."""

from __future__ import annotations

from pathlib import Path

from liverpipe.logging_setup import setup_case_logging


def test_case_logging_is_idempotent_and_writes_file(tmp_path: Path) -> None:
    log_dir = tmp_path / "logs"
    logger1 = setup_case_logging("LIVER_0001", log_dir)
    handler_count_first = len(logger1.handlers)
    logger2 = setup_case_logging("LIVER_0001", log_dir)
    assert logger1 is logger2
    assert len(logger2.handlers) == handler_count_first == 2

    logger2.info("step complete")
    for h in logger2.handlers:
        h.flush()
    content = (log_dir / "pipeline.log").read_text(encoding="utf-8")
    assert "step complete" in content
    for h in list(logger2.handlers):
        h.close()
        logger2.removeHandler(h)
