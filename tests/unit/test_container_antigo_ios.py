"""Autocorreção de caminho de container iOS antigo no config.ini.

O UUID do container do app muda a cada reinstalação. Um ``directory``
gravado com o UUID antigo e o mesmo sufixo ``Documents/...`` é
regravado uma vez como ``~/Documents/...`` (portátil), e o aviso de
destino indisponível some. Destino externo realmente indisponível
(iCloud/Arquivos) é preservado sem regravar. O amazon não tem
``video_directory`` (sem vídeo na plataforma): só ``directory``.
"""

import os

import pytest

from amazon_dl.configuracao import paths
from amazon_dl.configuracao import settings as s

pytestmark = pytest.mark.unit

UUID_ATUAL = "11111111-2222-3333-4444-555555555555"
UUID_ANTIGO = "AAAAAAAA-BBBB-CCCC-DDDD-EEEEEEEEEEEE"
BASE = "/private/var/mobile/Containers/Data/Application"


@pytest.fixture()
def ios(tmp_path, monkeypatch):
    casa = tmp_path / "Containers" / "Data" / "Application" / UUID_ATUAL
    (casa / "Documents").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(casa))
    monkeypatch.setenv("AMAZON_MUSIC_ULTRA_DOCUMENTS", str(casa / "Documents"))
    monkeypatch.setattr(paths, "eh_ios", lambda: True)
    return casa


def _gravar_config(pasta_config, directory):
    os.makedirs(pasta_config, exist_ok=True)
    caminho = s.caminho_config(pasta_config)
    with open(caminho, "w", encoding="utf-8") as arquivo:
        arquivo.write(f"[amazon-music-ultra]\ndirectory = {directory}\n")
    return caminho


def test_container_antigo_regrava_uma_vez_como_portatil(ios, pasta_config):
    antigo = f"{BASE}/{UUID_ANTIGO}/Documents/Amazon Music Downloads"
    caminho = _gravar_config(pasta_config, antigo)

    cfg = s.carregar(pasta_config)
    # Mesmo sufixo, no container atual.
    assert cfg.directory == str(ios / "Documents" / "Amazon Music Downloads")
    texto = open(caminho, encoding="utf-8").read()
    assert "directory = ~/Documents/Amazon Music Downloads" in texto
    assert UUID_ANTIGO not in texto

    # Segunda leitura: já portátil, não regrava de novo.
    antes = open(caminho, encoding="utf-8").read()
    mtime = os.stat(caminho).st_mtime_ns
    assert s.carregar(pasta_config).directory == cfg.directory
    assert open(caminho, encoding="utf-8").read() == antes
    assert os.stat(caminho).st_mtime_ns == mtime


def test_container_antigo_so_documents(ios, pasta_config):
    caminho = _gravar_config(pasta_config, f"{BASE}/{UUID_ANTIGO}/Documents")
    assert s.carregar(pasta_config).directory == str(ios / "Documents")
    assert "directory = ~/Documents\n" in open(caminho, encoding="utf-8").read()


def test_externo_indisponivel_preservado_sem_regravar(ios, pasta_config):
    externo = (
        "/private/var/mobile/Library/Mobile Documents/"
        "iCloud~AsheKube~app~a-Shell/Documents/Amazon Music Downloads"
    )
    caminho = _gravar_config(pasta_config, externo)
    antes = open(caminho, encoding="utf-8").read()
    cfg = s.carregar(pasta_config)
    # Preservado como está (pode voltar a ficar disponível).
    assert cfg.directory == externo
    assert open(caminho, encoding="utf-8").read() == antes


def test_container_atual_nao_mexe(ios, pasta_config):
    atual = f"{BASE}/{UUID_ATUAL}/Documents/Amazon Music Downloads"
    caminho = _gravar_config(pasta_config, atual)
    antes = open(caminho, encoding="utf-8").read()
    s.carregar(pasta_config)
    assert open(caminho, encoding="utf-8").read() == antes


def test_container_antigo_sem_documents_nao_regrava(ios, pasta_config):
    # Sem o sufixo Documents/... não é o mesmo destino: não autocorrige.
    caminho = _gravar_config(pasta_config, f"{BASE}/{UUID_ANTIGO}/Amazon Downloads")
    antes = open(caminho, encoding="utf-8").read()
    s.carregar(pasta_config)
    assert open(caminho, encoding="utf-8").read() == antes


def test_fora_do_ios_nao_regrava(tmp_path, pasta_config, monkeypatch):
    monkeypatch.setattr(paths, "eh_ios", lambda: False)
    antigo = f"{BASE}/{UUID_ANTIGO}/Documents/Amazon Music Downloads"
    caminho = _gravar_config(pasta_config, antigo)
    antes = open(caminho, encoding="utf-8").read()
    assert s.carregar(pasta_config).directory == antigo
    assert open(caminho, encoding="utf-8").read() == antes


def test_dry_run_nao_regrava_config(ios, pasta_config, capsys):
    from amazon_dl import cli

    antigo = f"{BASE}/{UUID_ANTIGO}/Documents/Amazon Music Downloads"
    caminho = _gravar_config(pasta_config, antigo)
    antes = open(caminho, encoding="utf-8").read()
    assert cli.main(
        ["dl", "https://music.amazon.com/albums/B077FLX9ZQ", "--dry-run"]
    ) == 0
    assert "dry-run" in capsys.readouterr().out
    # Simulação não grava nada: arquivo idêntico, autocorreção fica
    # para a primeira execução de verdade.
    assert open(caminho, encoding="utf-8").read() == antes
    s.carregar(pasta_config)
    assert "directory = ~/Documents/Amazon Music Downloads" in open(
        caminho, encoding="utf-8"
    ).read()


def test_helper_casos_de_borda(ios):
    f = paths.caminho_portatil_container_antigo
    assert f(f"{BASE}/{UUID_ANTIGO}/Documents/A/B") == "~/Documents/A/B"
    assert f(f"{BASE}/{UUID_ANTIGO}/Documents") == "~/Documents"
    assert f(f"{BASE}/{UUID_ATUAL}/Documents/A") is None
    assert f("/private/var/mobile/Library/Mobile Documents/x/Documents/A") is None
    assert f(f"{BASE}/{UUID_ANTIGO}/Library/A") is None
    assert f("~/Documents/A") is None
    assert f("Documents/A") is None
    assert f("") is None
    # Travessia que sai de Documents não vira portátil.
    assert f(f"{BASE}/{UUID_ANTIGO}/Documents/../Library") is None
