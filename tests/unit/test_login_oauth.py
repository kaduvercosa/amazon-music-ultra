"""Login OAuth de aparelho: fluxo principal, cookie só alternativa.

Transporte falso injetado: nenhum teste toca a rede real. Trava URL
com PKCE, extração do código da URL final, registro guardando tokens
sem expor segredo, renovação, recusa com alternativa oferecida e
estado/auth sem vazar token.
"""

from __future__ import annotations

import json
import time
from urllib.parse import parse_qs, urlparse

import pytest

from amazon_dl.api import auth, oauth
from amazon_dl.cli import login as login_mod
from amazon_dl.cli import main
from amazon_dl.nucleo.exceptions import AuthError

URL_FINAL = (
    "https://www.amazon.com/ap/maplanding"
    "?openid.oa2.authorization_code=codigo-secreto&openid.mode=id_res"
)


def _resposta_registro(status=200):
    def transporte(url, corpo):
        assert url == "https://api.amazon.com.br/auth/register"
        assert corpo["auth_data"]["authorization_code"] == "codigo-secreto"
        assert corpo["auth_data"]["code_algorithm"] == "SHA-256"
        assert corpo["registration_data"]["device_type"] == oauth.DEVICE_TYPE
        if status != 200:
            return status, {"error": "recusado"}
        return 200, {
            "response": {
                "success": {
                    "tokens": {
                        "bearer": {
                            "access_token": "access-secreto",
                            "refresh_token": "refresh-secreto",
                            "expires_in": 3600,
                        },
                        "mac_dms": {
                            "adp_token": "adp-secreto",
                            "device_private_key": "chave-secreta",
                        },
                        "website_cookies": [
                            {"Name": "session-id", "Value": "abc"},
                            {"Name": "at-main", "Value": "tok"},
                        ],
                        "store_authentication_cookie": {},
                    },
                    "extensions": {
                        "device_info": {},
                        "customer_info": {"name": "Eduardo"},
                    },
                }
            }
        }

    return transporte


def test_iniciar_monta_url_pkce_e_regiao():
    fluxo = oauth.iniciar("com.br")
    params = parse_qs(urlparse(fluxo.url).query)
    assert fluxo.url.startswith("https://www.amazon.com/ap/signin?")
    assert params["openid.oa2.code_challenge_method"] == ["S256"]
    assert params["openid.oa2.scope"] == ["device_auth_access"]
    assert params["openid.return_to"] == ["https://www.amazon.com/ap/maplanding"]
    assert params["marketPlaceId"] == ["A2Q3Y263D00KWC"]
    assert params["language"] == ["pt_BR"]
    assert fluxo.code_verifier not in fluxo.url
    # América do Norte não manda marketplace na referência.
    assert "marketPlaceId" not in parse_qs(urlparse(oauth.iniciar("com").url).query)


@pytest.mark.parametrize(
    "bruto,trecho",
    [
        ("", "nada foi colado"),
        ("session-id=abc", "não é a URL final"),
        ("https://www.amazon.com/ap/signin", "não tem código"),
    ],
)
def test_extrair_codigo_recusa_com_erro_claro(bruto, trecho):
    with pytest.raises(AuthError, match=trecho):
        oauth.extrair_codigo(bruto)
    assert oauth.extrair_codigo(URL_FINAL) == "codigo-secreto"


def test_registrar_guarda_tokens_sem_expor(pasta_config):
    fluxo = oauth.iniciar("com.br")
    sessao = oauth.registrar(fluxo, "codigo-secreto", transporte=_resposta_registro())
    assert sessao.metodo == "oauth" and sessao.cliente_nome == "Eduardo"
    assert sessao.cookie == "session-id=abc; at-main=tok"
    auth.salvar_sessao(sessao, pasta_config)
    assert auth.tem_login(pasta_config)
    estado = auth.estado_login(pasta_config)
    assert estado["metodo"] == "oauth" and estado["tem_refresh_token"] is True
    for segredo in ("access-secreto", "refresh-secreto", "adp-secreto", "chave-secreta"):
        assert segredo not in json.dumps(estado)


def test_registrar_recusa_nao_guarda_nada(pasta_config):
    fluxo = oauth.iniciar("com.br")
    with pytest.raises(AuthError, match="alternativa"):
        oauth.registrar(fluxo, "codigo-secreto", transporte=_resposta_registro(400))
    assert not auth.tem_login(pasta_config)


def test_renovar_so_quando_vencido():
    sessao = auth.Sessao(
        metodo="oauth",
        regiao="com.br",
        access_token="velho",
        refresh_token="refresh-secreto",
        token_expira_em=int(time.time()) - 10,
    )
    chamadas = []

    def transporte(url, corpo):
        chamadas.append((url, corpo))
        assert corpo["source_token_type"] == "refresh_token"
        return 200, {"access_token": "novo", "expires_in": 3600}

    renovada = oauth.renovar(sessao, transporte=transporte)
    assert renovada.access_token == "novo" and len(chamadas) == 1
    # Ainda válido: não chama a rede de novo.
    oauth.renovar(renovada, transporte=transporte)
    assert len(chamadas) == 1


def test_login_oauth_guiado_e_principal(pasta_config, capsys):
    respostas = iter(["com.br"])
    guardou, regiao = login_mod.executar_login(
        pasta_config,
        perguntar=lambda prompt: next(respostas),
        oculto=lambda prompt: URL_FINAL,
        transporte=_resposta_registro(),
    )
    saida = capsys.readouterr().out
    assert guardou and regiao == "com.br"
    assert "OAuth" in saida and "maplanding" in saida
    assert "codigo-secreto" not in saida and "refresh-secreto" not in saida
    assert auth.estado_login(pasta_config)["metodo"] == "oauth"


def test_login_oauth_recusado_oferece_cookie(pasta_config, capsys):
    respostas = iter(["com.br", "s"])
    prompts: list[str] = []

    def perguntar(prompt):
        prompts.append(prompt)
        return next(respostas)

    guardou, _regiao = login_mod.executar_login(
        pasta_config,
        perguntar=perguntar,
        oculto=lambda prompt: (
            URL_FINAL if "URL final" in prompt else "session-id=abc; at-main=tok"
        ),
        transporte=_resposta_registro(400),
    )
    assert guardou
    assert auth.estado_login(pasta_config)["metodo"] == "cookie"
    assert any("alternativa por cookie" in prompt for prompt in prompts)


def test_login_oauth_pular_no_assistente(pasta_config):
    guardou, regiao = login_mod.executar_login(
        pasta_config,
        permitir_pular=True,
        perguntar=lambda prompt: "com.br",
        oculto=lambda prompt: "",
        transporte=_resposta_registro(),
    )
    assert not guardou and regiao == "com.br"
    assert not auth.tem_login(pasta_config)


def test_cli_login_help_mostra_oauth_e_cookie(capsys):
    with pytest.raises(SystemExit):
        main(["login", "--help"])
    saida = capsys.readouterr().out
    assert "OAuth" in saida and "--cookie" in saida and "maplanding" in saida


def test_tokens_nulos_nao_sobrescrevem_sessao_anterior(pasta_config):
    auth.salvar_cookie("session-id=antigo", pasta_config)

    def transporte(url, corpo):
        return 200, {
            "response": {
                "success": {
                    "tokens": {"bearer": {"access_token": None, "refresh_token": None}}
                }
            }
        }

    respostas = iter(["trocar", "com.br", "n"])
    with pytest.raises(AuthError):
        login_mod.executar_login(
            pasta_config,
            perguntar=lambda prompt: next(respostas),
            oculto=lambda prompt: URL_FINAL,
            transporte=transporte,
        )
    assert auth.carregar_cookie(pasta_config) == "session-id=antigo"


def test_resposta_nula_vira_auth_error():
    fluxo = oauth.iniciar("com.br")
    with pytest.raises(AuthError, match="sem os tokens"):
        oauth.registrar(
            fluxo, "codigo-secreto", transporte=lambda url, corpo: (200, {"response": None})
        )


def test_garantir_sessao_renova_e_grava(pasta_config):
    sessao = auth.Sessao(
        metodo="oauth",
        regiao="com.br",
        cookie="session-id=abc",
        access_token="velho",
        refresh_token="refresh-secreto",
        token_expira_em=int(time.time()) - 10,
    )
    auth.salvar_sessao(sessao, pasta_config)
    pronta = oauth.garantir_sessao(
        pasta_config,
        transporte=lambda url, corpo: (200, {"access_token": "novo", "expires_in": 3600}),
    )
    assert pronta.access_token == "novo"
    assert auth.carregar_sessao(pasta_config).access_token == "novo"


def test_assistente_segue_sem_login_se_oauth_recusado(pasta_config, capsys):
    respostas = iter(["com.br", "n"])
    guardou, regiao = login_mod.executar_login(
        pasta_config,
        permitir_pular=True,
        perguntar=lambda prompt: next(respostas),
        oculto=lambda prompt: URL_FINAL,
        transporte=lambda url, corpo: (400, {}),
    )
    assert not guardou and regiao == "com.br"
    assert "Seguindo sem login" in capsys.readouterr().out


def test_colagem_sem_ocultar_degrada_visivel_avisando(monkeypatch, capsys):
    import getpass
    import io
    import warnings

    def getpass_com_eco(prompt=""):
        warnings.warn("eco ativo", getpass.GetPassWarning, stacklevel=2)
        return "segredo"

    # Sem terminal POSIX, cai para o getpass — que aqui não oculta.
    # Em vez de recusar e deixar o login impossível, degrada para a
    # leitura visível avisando antes na tela.
    monkeypatch.setattr(login_mod, "_candidatos_tty", lambda: [])
    monkeypatch.setattr("amazon_dl.cli.login.getpass.getpass", getpass_com_eco)
    monkeypatch.setattr(login_mod.sys, "stdin", io.StringIO("colado-visivel\n\n"))
    monkeypatch.setattr(login_mod.sys, "stderr", io.StringIO())
    assert login_mod.oculto_padrao("Cole:\n- ") == "colado-visivel"
    assert "aparecer na tela" in capsys.readouterr().out


def test_renovacao_nao_sobrescreve_login_mais_recente(pasta_config):
    antiga = auth.Sessao(
        metodo="oauth",
        regiao="com.br",
        cookie="session-id=ana",
        access_token="velho",
        refresh_token="refresh-ana",
        token_expira_em=int(time.time()) - 10,
        device_serial="serial-ana",
    )
    auth.salvar_sessao(antiga, pasta_config)

    def transporte(url, corpo):
        # Outro terminal troca de conta enquanto a Amazon responde.
        auth.salvar_cookie("session-id=bruno", pasta_config)
        return 200, {"access_token": "novo-ana", "expires_in": 3600}

    pronta = oauth.garantir_sessao(pasta_config, transporte=transporte)
    assert pronta.cookie == "session-id=bruno"
    assert auth.carregar_cookie(pasta_config) == "session-id=bruno"


def test_assistente_nao_grava_regiao_de_login_descartado(pasta_config):
    auth.salvar_cookie("session-id=br", pasta_config)
    respostas = iter(["trocar", "co.uk", "n"])
    guardou, regiao = login_mod.executar_login(
        pasta_config,
        regiao_atual="com.br",
        permitir_pular=True,
        perguntar=lambda prompt: next(respostas),
        oculto=lambda prompt: URL_FINAL,
        transporte=lambda url, corpo: (400, {}),
    )
    assert not guardou and regiao == "com.br"
    assert auth.carregar_cookie(pasta_config) == "session-id=br"
