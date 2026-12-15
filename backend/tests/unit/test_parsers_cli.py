"""KAF-37: the offline parsers are wired to a tested CLI entrypoint."""

import json

import pytest

from backend.src.ingestion.parsers.__main__ import main


def test_parsers_cli_terminal_handler(tmp_path, capsys):
    lines = [
        json.dumps(
            {
                "timestamp": "2026-01-01T00:00:00Z",
                "atm_id": "ATM-CLI-1",
                "event_type": "BOOT",
                "log_level": "INFO",
                "message": "started",
            }
        ),
        "{not json}",
    ]
    path = tmp_path / "terminal.jsonl"
    path.write_text("\n".join(lines), encoding="utf-8")

    rc = main(["--parser", "terminal-handler", "--file", str(path)])
    out, err = capsys.readouterr()

    assert rc == 0
    row = json.loads(out.strip())
    assert row["atm_id"] == "ATM-CLI-1"
    assert row["source"] == "TERMINAL_HANDLER"
    assert "parsed=1 failed=1" in err


def test_parsers_cli_unknown_parser_exits(tmp_path):
    with pytest.raises(SystemExit):
        main(["--parser", "nope", "--file", str(tmp_path / "x.jsonl")])
