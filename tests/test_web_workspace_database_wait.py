import threading
import time

import duckdb

from fplagent_web import workspace as w


def test_workspace_read_waits_for_a_refresh_writing_the_database(tmp_path, monkeypatch):
    path = tmp_path / "db.duckdb"
    writer = duckdb.connect(str(path))
    writer.execute("create table t as select 1 as x")
    monkeypatch.setattr(w, "DATABASE_BUSY_WAIT", 0.05)
    builder = w.WorkspaceBuilder.__new__(w.WorkspaceBuilder)
    builder.database_path = path
    threading.Timer(0.2, writer.close).start()
    started = time.monotonic()
    connection = builder._connection()
    assert time.monotonic() - started >= 0.15
    assert connection.execute("select x from t").fetchone() == (1,)
