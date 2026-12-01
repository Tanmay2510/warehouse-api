from pathlib import Path

from config.env import database_config, env_bool, env_list


def test_database_url_takes_precedence_over_sqlite_path():
    cfg = database_config(
        {"DATABASE_URL": "postgres://u:p@db.example:5432/wh", "SQLITE_PATH": "/tmp/x.sqlite3"},
        "/base",
    )
    assert cfg["ENGINE"] == "django.db.backends.postgresql"
    assert cfg["NAME"] == "wh"
    assert cfg["HOST"] == "db.example"


def test_sqlite_path_is_used_when_no_database_url(tmp_path):
    target = tmp_path / "eval.sqlite3"
    cfg = database_config({"SQLITE_PATH": str(target)}, "/base")
    assert cfg["ENGINE"] == "django.db.backends.sqlite3"
    assert Path(cfg["NAME"]) == target
    assert cfg["OPTIONS"]["transaction_mode"] == "IMMEDIATE"


def test_default_sqlite_file_in_base_dir():
    cfg = database_config({}, "/base")
    assert Path(cfg["NAME"]) == Path("/base") / "db.sqlite3"


def test_env_helpers():
    assert env_bool({"X": "TRUE"}, "X") is True
    assert env_bool({"X": ""}, "X", default=True) is True
    assert env_bool({}, "X") is False
    assert env_list({"L": " a, ,b "}, "L") == ["a", "b"]
