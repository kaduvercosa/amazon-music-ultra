import os

import pytest

from amazon_dl.configuracao import settings as s
from amazon_dl.nucleo.exceptions import ConfigError

pytestmark = pytest.mark.unit


def test_padrao_e_roundtrip(pasta_config, tmp_path):
    cfg = s.carregar(pasta_config)
    cfg.directory = str(tmp_path / "Musicas")
    s.salvar(cfg, pasta_config)
    assert s.carregar(pasta_config).directory == str(tmp_path / "Musicas")


def test_definir_e_chave_desconhecida(pasta_config):
    assert s.definir("quality", "1", pasta_config).quality == 1
    with pytest.raises(ConfigError):
        s.definir("nao_existe", "x", pasta_config)


def test_pasta_vazia_e_raiz_recusadas():
    with pytest.raises(ConfigError):
        s.normalizar_pasta_download("", "directory")
    with pytest.raises(ConfigError):
        s.normalizar_pasta_download("/", "directory")


def test_pwd_expandido(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert s.normalizar_pasta_download("$PWD/Amazon Downloads") == str(tmp_path / "Amazon Downloads")
    assert os.path.isabs(s.normalizar_pasta_download("relativa"))
