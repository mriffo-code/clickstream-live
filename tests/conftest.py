from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[1]


def load(name: str, relpath: str) -> ModuleType:
    """Import a module by path (`lambda` is a keyword and two folders have an app.py)."""
    path = ROOT / relpath
    sys.path.insert(0, str(path.parent))
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(autouse=True)
def aws_env(monkeypatch: pytest.MonkeyPatch) -> None:
    # Fake credentials: tests must never reach a real account or LocalStack.
    monkeypatch.delenv("AWS_ENDPOINT_URL", raising=False)
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-2")
    monkeypatch.setenv("STREAM_NAME", "clickstream")
    monkeypatch.setenv("METRICS_TABLE", "metrics_minute")
    monkeypatch.setenv("PRODUCTS_TABLE", "product_counts")
    monkeypatch.setenv("DLQ_BUCKET", "clickstream-dlq-test")
