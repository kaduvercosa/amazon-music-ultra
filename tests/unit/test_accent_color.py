"""Regressão: ``accent_color`` nomeado/inválido nunca bloqueia comando.

No aparelho real, ``accent_color = red`` no config.ini levantava
``ErroConfig`` na validação da tabela do ultra-core (só ``R;G;B``) e
derrubava o ``login`` -- e até o ``config set accent_color 255;0;0``
que corrigiria, porque a CLI carrega as configurações antes. Nome
básico válido (EN/pt-BR) tem que ser aceito e aplicado; inválido cai
na cor padrão com aviso claro, sem bloquear nada. Ponte local igual
à dos irmãos até o núcleo publicar a correção de raiz.
"""

from __future__ import annotations

import os

import pytest

from amazon_dl import cli
from amazon_dl.configuracao import accent
from amazon_dl.configuracao import settings as s
from amazon_dl.configuracao.accent import normalizar_accent
from amazon_dl.nucleo.exceptions import ConfigError
from amazon_dl.ui.apresentacao import terminal

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _avisos_limpos():
    accent._AVISADOS.clear()
    yield
    accent._AVISADOS.clear()


@pytest.mark.parametrize(
    "bruto,esperado",
    [
        ("red", "255;0;0"),
        ("vermelho", "255;0;0"),
        ("VERMELHO", "255;0;0"),
        ("Blue", "0;0;255"),
        ("azul", "0;0;255"),
        ("verde", "0;128;0"),
        ("salmão", "250;128;114"),
        ("azul-aço", "95;168;211"),
        ("95;168;211", "95;168;211"),
        ("255, 0, 0", "255;0;0"),
        ("", ""),
        ("   ", ""),
    ],
)
def test_normalizar_accent_nome_e_rgb(bruto, esperado):
    aplicado, aviso = normalizar_accent(bruto)
    assert aplicado == esperado
    assert aviso is None


@pytest.mark.parametrize("bruto", ["banana", "999;0;0", "1;2", "#ff0000"])
def test_normalizar_accent_invalido_cai_no_padrao_com_aviso(bruto):
    aplicado, aviso = normalizar_accent(bruto)
    assert aplicado == "95;168;211"
    assert aviso is not None
    assert "accent_color inválido" in aviso
    assert "cor padrão" in aviso


def _gravar_config(pasta: str, accent_color: str) -> str:
    os.makedirs(pasta, exist_ok=True)
    caminho = os.path.join(pasta, "config.ini")
    with open(caminho, "w", encoding="utf-8") as fh:
        fh.write(f"[amazon-music-ultra]\nquality = 1\naccent_color = {accent_color}\n")
    return caminho


def test_carregar_red_aplica_vermelho_e_preserva_o_resto(pasta_config):
    caminho = _gravar_config(pasta_config, "red")
    cfg = s.carregar(pasta_config)
    assert cfg.accent_color == "255;0;0"
    assert cfg.quality == 1  # o resto do config não se perde
    cfg.validate()  # não levanta
    # O arquivo do usuário não é reescrito pela resolução.
    assert "accent_color = red" in open(caminho, encoding="utf-8").read()
    assert s.aviso_accent(pasta_config) is None  # nome válido não é aviso


def test_carregar_invalido_padrao_com_aviso_uma_vez(pasta_config, capsys):
    _gravar_config(pasta_config, "banana-accent-teste")
    cfg = s.carregar(pasta_config)
    assert cfg.accent_color == "95;168;211"
    assert cfg.quality == 1
    cfg.validate()  # inválido nunca bloqueia
    s.carregar(pasta_config)  # relê no mesmo comando: aviso não repete
    erro = capsys.readouterr().err
    assert erro.count("accent_color inválido") == 1
    assert "usando a cor padrão" in erro
    assert s.aviso_accent(pasta_config) is not None  # doctor aponta


def test_config_set_destrava_com_red_no_arquivo(pasta_config, capsys):
    # O caso do aparelho: nem o config set que corrigiria abria.
    _gravar_config(pasta_config, "red")
    assert cli.main(["config", "set", "accent_color", "255;0;0"]) == 0
    assert "accent_color: 255;0;0" in capsys.readouterr().out
    assert s.carregar(pasta_config).accent_color == "255;0;0"


def test_config_set_nome_grava_rgb_canonico(pasta_config):
    _gravar_config(pasta_config, "95;168;211")
    assert s.definir("accent_color", "vermelho", pasta_config).accent_color == "255;0;0"
    caminho = os.path.join(pasta_config, "config.ini")
    assert "accent_color = 255;0;0" in open(caminho, encoding="utf-8").read()


def test_config_set_invalido_erro_claro_sem_gravar(pasta_config):
    caminho = _gravar_config(pasta_config, "red")
    with pytest.raises(ConfigError, match="accent_color inválido"):
        s.definir("accent_color", "banana-set", pasta_config)
    assert "accent_color = red" in open(caminho, encoding="utf-8").read()


def test_login_status_red_nao_bloqueia(pasta_config, capsys):
    _gravar_config(pasta_config, "red")
    # Sem sessão guardada o status sai 1, mas chega ao login: nada de
    # erro de accent_color bloqueando antes.
    assert cli.main(["login", "--status"]) == 1
    saida = capsys.readouterr()
    assert "sem sessão guardada" in saida.out
    assert "inválido" not in saida.err


def test_config_show_json_invalido_aviso_so_no_stderr(pasta_config, capsys):
    _gravar_config(pasta_config, "banana-config-show")
    assert cli.main(["config", "show", "--json"]) == 0
    saida = capsys.readouterr()
    assert '"accent_color": "95;168;211"' in saida.out
    assert "accent_color inválido" in saida.err


def test_doctor_aponta_accent_invalido(pasta_config, capsys):
    _gravar_config(pasta_config, "banana-doctor")
    assert cli.main(["doctor", "--json"]) == 0
    saida = capsys.readouterr()
    assert '"nome": "accent_color"' in saida.out
    assert "accent_color inválido" in saida.out


def test_terminal_resolve_nome_e_invalido(capsys):
    assert terminal("red").accent.rgb == (255, 0, 0)
    assert terminal("banana-terminal").accent.rgb == (95, 168, 211)
    assert "accent_color inválido" in capsys.readouterr().err
