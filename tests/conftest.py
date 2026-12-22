"""Gemeinsame Einstellungen für alle Tests: kein Download von Wörterbüchern (kein Internet in Tests)."""
import pytest


@pytest.fixture(autouse=True)
def _kein_woerterbuch(monkeypatch):
    from autopilot import lektorat

    monkeypatch.setattr(lektorat, "woerterbuch", lambda *a, **k: None)
