"""Fixtures comuns: config isolada em tmp, sem rede."""

import pytest


@pytest.fixture()
def pasta_config(tmp_path, monkeypatch):
    monkeypatch.setenv("AMAZON_MUSIC_ULTRA_CONFIG_DIR", str(tmp_path / "config"))
    return str(tmp_path / "config")
