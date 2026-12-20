"""Login guiado, auth e documentação: regressões da queixa do Eduardo.

Ele não conseguia fazer login nem achava como na documentação. Estes
testes travam: instrução passo a passo na tela e no --help, validação
de formato com erro claro, cookies.txt, estado sem expor segredo e
docs de login existindo de verdade.
"""

from __future__ import annotations

import json
import os

import pytest

from amazon_dl.api import auth
from amazon_dl.cli import login as login_mod
from amazon_dl.cli import main
from amazon_dl.nucleo.exceptions import AuthError

COOKIE = "session-id=abc123; ubid-main=xyz; at-main=token-secreto"


def test_normalizar_aceita_prefixo_e_aspas():
    sessao = auth.normalizar_cookie(f'  Cookie: "{COOKIE}"  ')
    assert sessao.nomes == ["session-id", "ubid-main", "at-main"]
    assert sessao.tem_cookie_de_sessao


@pytest.mark.parametrize(
    "bruto,trecho",
    [
        ("", "nada foi colado"),
        ("https://music.amazon.com.br/albums/B077FLX9ZQ", "isso é uma URL"),
        ('{"cookie": "x"}', "parece JSON"),
        ("session-id sem igual", "sem '='"),
    ],
)
def test_normalizar_recusa_com_erro_claro(bruto, trecho):
    with pytest.raises(AuthError, match=trecho):
        auth.normalizar_cookie(bruto)


def test_cookies_txt_filtra_amazon_e_detecta_regiao(tmp_path):
    arquivo = tmp_path / "cookies.txt"
    arquivo.write_text(
        "# Netscape HTTP Cookie File\n"
        ".music.amazon.com.br\tTRUE\t/\tTRUE\t9999999999\tsession-id\tabc\n"
        "#HttpOnly_.amazon.com.br\tTRUE\t/\tTRUE\t9999999999\tat-main\ttok\n"
        ".google.com\tTRUE\t/\tTRUE\t9999999999\tSID\tnao-guardar\n",
        encoding="utf-8",
    )
    sessao = auth.ler_cookies_txt(str(arquivo))
    assert sessao.regiao == "com.br"
    assert "nao-guardar" not in sessao.cookie
    assert sessao.origem == "arquivo"


def test_cookies_txt_vencido_recusado(tmp_path):
    arquivo = tmp_path / "cookies.txt"
    arquivo.write_text(
        ".amazon.com\tTRUE\t/\tTRUE\t1000000000\tsession-id\tabc\n", encoding="utf-8"
    )
    with pytest.raises(AuthError, match="vencidos"):
        auth.ler_cookies_txt(str(arquivo))


def test_estado_nunca_expoe_cookie(pasta_config):
    auth.salvar_cookie(COOKIE, pasta_config)
    estado = auth.estado_login(pasta_config)
    assert estado["logado"] is True
    assert "token-secreto" not in json.dumps(estado)


def test_login_guiado_mostra_passo_a_passo_e_guarda(pasta_config, capsys):
    respostas = iter(["com.br"])
    guardou, regiao = login_mod.executar_login(
        pasta_config,
        metodo="cookie",
        perguntar=lambda prompt: next(respostas),
        oculto=lambda prompt: COOKIE,
    )
    saida = capsys.readouterr().out
    assert guardou and regiao == "com.br"
    assert "F12" in saida and "cookie:" in saida
    assert "token-secreto" not in saida
    assert auth.tem_login(pasta_config)


def test_login_guiado_sem_sessao_pede_confirmacao(pasta_config, capsys):
    respostas = iter(["com.br", "n"])
    with pytest.raises(AuthError, match="não guardado"):
        login_mod.executar_login(
            pasta_config,
            metodo="cookie",
            perguntar=lambda prompt: next(respostas),
            oculto=lambda prompt: "foo=bar; baz=qux",
        )
    assert "nenhum cookie de sessão" in capsys.readouterr().out
    assert not auth.tem_login(pasta_config)


def test_login_existente_manter_e_trocar(pasta_config):
    auth.salvar_cookie(COOKIE, pasta_config)
    guardou, _ = login_mod.executar_login(
        pasta_config, perguntar=lambda prompt: "", oculto=lambda prompt: COOKIE
    )
    assert guardou is False


def test_instrucoes_mencionam_iphone_e_senha():
    texto = "\n".join(login_mod.instrucoes_cookie("com.br"))
    assert "music.amazon.com.br" in texto
    assert "iPhone" in texto
    assert "Nunca cole sua senha" in texto


def test_docs_de_login_existem_e_explicam():
    raiz = os.path.join(os.path.dirname(__file__), "..", "..")
    login_md = open(os.path.join(raiz, "docs", "LOGIN.md"), encoding="utf-8").read()
    readme = open(os.path.join(raiz, "README.md"), encoding="utf-8").read()
    comandos = open(os.path.join(raiz, "docs", "COMANDOS.md"), encoding="utf-8").read()
    for texto in (login_md, readme):
        assert "amdl login" in texto
        assert "OAuth" in texto
    assert "F12" in login_md and "maplanding" in login_md
    assert "cookies.txt" in login_md and "iPhone" in login_md
    assert "login" in comandos and "auth" in comandos


def test_cli_auth_sem_login_sai_1(pasta_config, capsys):
    assert main(["auth"]) == 1
    assert "amdl login" in capsys.readouterr().out


def test_cli_dl_sem_login_manda_logar(pasta_config, capsys):
    codigo = main(["dl", "https://music.amazon.com.br/albums/B077FLX9ZQ"])
    assert codigo == 1
    assert "amdl login" in capsys.readouterr().err
