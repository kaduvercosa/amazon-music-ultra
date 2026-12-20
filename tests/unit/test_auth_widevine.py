import os
import stat

import pytest

from amazon_dl.api import auth
from amazon_dl.downloads import widevine
from amazon_dl.nucleo.exceptions import AuthError, WidevineIndisponivelError

pytestmark = pytest.mark.unit


def test_cookie_roundtrip_e_permissao(pasta_config):
    caminho = auth.salvar_cookie("session-id=abc; ubid=xyz", pasta_config)
    assert auth.tem_login(pasta_config)
    assert stat.S_IMODE(os.stat(caminho).st_mode) == 0o600
    assert auth.logout(pasta_config) and not auth.tem_login(pasta_config)


def test_cookie_invalido_e_validacao(pasta_config):
    with pytest.raises(AuthError):
        auth.salvar_cookie("", pasta_config)
    with pytest.raises(AuthError):
        auth.validar(pasta_config)  # sem login
    auth.salvar_cookie("a=b", pasta_config)
    auth.validar(pasta_config)  # com sessão: quem valida é a chamada assinada


def test_customer_id_roundtrip_e_sessao_antiga(pasta_config):
    sessao = auth.Sessao(metodo="oauth", refresh_token="r", customer_id="C1")
    auth.salvar_sessao(sessao, pasta_config)
    assert auth.carregar_sessao(pasta_config).customer_id == "C1"


def test_widevine_degrada_claro():
    assert "widevine" in widevine.estado("").lower() or "CDM" in widevine.estado("")
    if not widevine.extra_instalado():
        with pytest.raises(WidevineIndisponivelError):
            widevine.exigir("")
