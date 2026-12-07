"""pytest 会话级隔离：每个测试进程使用独立的全新数据仓库，避免历史操作污染场景断言。"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

if not os.environ.get("WORKBENCH_DB"):
    _dir = Path(tempfile.mkdtemp(prefix="workbench-pytest-"))
    os.environ["WORKBENCH_DB"] = str(_dir / "workbench.sqlite3")
