"""Caminhos no Documents (iOS/a-Shell) e descoberta do .wvd do usuário.

Só arquivos falsos: o programa localiza um ``.wvd`` existente colocado
pelo usuário, nunca cria nem lê o conteúdo para exibição.
"""

import os

import pytest

from amazon_dl.configuracao import paths
from amazon_dl.configuracao import settings as s

pytestmark = pytest.mark.unit


@pytest.fixture()
def documents(tmp_path, monkeypatch):
    pasta = tmp_path / "Documents"
    pasta.mkdir()
    monkeypatch.setenv("AMAZON_MUSIC_ULTRA_DOCUMENTS", str(pasta))
    return pasta


def _wvd(pasta, nome="device.wvd", conteudo=b"falso"):
    pasta.mkdir(parents=True, exist_ok=True)
    arquivo = pasta / nome
    arquivo.write_bytes(conteudo)
    return str(arquivo)


def test_config_e_credenciais_estaveis_no_documents_ios(documents, monkeypatch):
    monkeypatch.delenv("AMAZON_MUSIC_ULTRA_CONFIG_DIR", raising=False)
    monkeypatch.setattr(paths, "eh_ios", lambda: True)
    esperado = str(documents / ".amazon-music-ultra")
    assert paths.pasta_config_padrao() == esperado
    assert paths.caminho_config() == os.path.join(esperado, "config.ini")
    assert paths.caminho_credenciais() == os.path.join(esperado, "credentials.json")


def test_descobre_wvd_na_raiz_e_registra_no_config(documents, pasta_config):
    esperado = _wvd(documents)
    s.salvar(s.Settings(), pasta_config)
    cfg = s.carregar(pasta_config)
    assert cfg.widevine_cdm == esperado
    assert cfg.widevine_origem == "descoberto"
    # Registro automático: o caminho entrou no config.ini existente.
    texto = open(s.caminho_config(pasta_config), encoding="utf-8").read()
    assert f"widevine_cdm = {esperado}" in texto
    # Segunda leitura já vem como configurado, sem reescrever.
    assert s.carregar(pasta_config).widevine_origem == "configurado"


def test_descobre_em_subpastas_combinadas(documents, pasta_config):
    esperado = _wvd(documents / "widevine", "meu-aparelho.wvd")
    cfg = s.carregar(pasta_config)
    assert cfg.widevine_cdm == esperado
    assert cfg.widevine_origem == "descoberto"


def test_pasta_de_config_vence_raiz_do_documents(documents, pasta_config):
    _wvd(documents, "device.wvd")
    esperado = _wvd(_pasta(pasta_config), "device.wvd")
    assert paths.descobrir_wvd(pasta_config) == esperado


def _pasta(caminho):
    from pathlib import Path

    return Path(caminho)


def test_configurado_existente_vence_descoberta(documents, pasta_config, tmp_path):
    _wvd(documents)
    escolhido = _wvd(tmp_path / "outro", "escolhido.wvd")
    s.salvar(s.Settings(widevine_cdm=escolhido), pasta_config)
    cfg = s.carregar(pasta_config)
    assert cfg.widevine_cdm == escolhido
    assert cfg.widevine_origem == "configurado"


def test_configurado_sumido_cai_para_descoberta(documents, pasta_config):
    esperado = _wvd(documents / ".amazon-music-ultra")
    s.salvar(s.Settings(widevine_cdm="/sumiu/device.wvd"), pasta_config)
    cfg = s.carregar(pasta_config)
    assert cfg.widevine_cdm == esperado
    assert cfg.widevine_origem == "descoberto"


def test_sem_wvd_nada_inventado(documents, pasta_config):
    cfg = s.carregar(pasta_config)
    assert cfg.widevine_cdm == ""
    assert cfg.widevine_origem == ""


def test_wvd_vazio_e_pasta_de_downloads_ignorados(documents, pasta_config):
    _wvd(documents, "device.wvd", conteudo=b"")
    _wvd(documents / "Amazon Music Downloads", "device.wvd")
    assert paths.descobrir_wvd(pasta_config) == ""


def test_nome_preferido_e_mais_recente(documents, pasta_config):
    _wvd(documents, "zzz.wvd")
    esperado = _wvd(documents, "device.wvd")
    assert paths.descobrir_wvd(pasta_config) == esperado


def test_config_set_nome_solto_resolve_no_documents(documents, pasta_config, monkeypatch):
    monkeypatch.setattr(paths, "eh_ios", lambda: True)
    cfg = s.definir("widevine_cdm", "device.wvd", pasta_config)
    assert cfg.widevine_cdm == str(documents / "device.wvd")


def test_doctor_mostra_caminhos_sem_segredo(documents, pasta_config, monkeypatch, capsys):
    from amazon_dl import cli

    esperado = _wvd(documents)
    s.salvar(s.Settings(), pasta_config)
    monkeypatch.setattr("amazon_dl.downloads.widevine.extra_instalado", lambda: True)
    assert cli.main(["doctor", "--json"]) == 0
    saida = capsys.readouterr().out
    assert "Configuração" in saida
    assert "Credenciais" in saida
    assert esperado in saida
    assert "descoberto em Documents" in saida
    assert "falso" not in saida
