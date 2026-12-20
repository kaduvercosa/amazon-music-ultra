"""Login OAuth de aparelho, igual ao desenho dos projetos de referência.

Fluxo (amzdl/OrpheusDL, inspiração de arquitetura — código próprio):
o programa monta a URL de login da Amazon com PKCE (S256) e um serial
de aparelho gerado na hora, o usuário entra no navegador (senha e 2FA
ficam só no navegador, nunca no programa), cai numa página em branco
(``/ap/maplanding``), cola a URL completa, e o programa troca o código
por tokens registrando o aparelho (``/auth/register``) e renova o
access token sozinho (``/auth/token``) a partir do refresh token.

Honestidade: esse é o fluxo interno do app mobile, não um fluxo
público documentado para terceiros, e ainda NÃO foi verificado contra
a conta real do Eduardo. Por isso cada resposta é conferida campo a
campo: se a Amazon recusar ou responder diferente do esperado, o erro
nomeia o passo e o status, sem ecoar segredo, e o login por cookie
(``amdl login --cookie``) continua como alternativa documentada.
Nenhum campo é inventado: o que a resposta não trouxer fica vazio.
"""

from __future__ import annotations

import base64
import hashlib
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qs, unquote, urlencode, urlparse

import httpx

from amazon_dl.api import auth
from amazon_dl.nucleo.exceptions import AuthError

# Identificação do app mobile na referência pública (device_type e
# assoc_handle do Amazon Music Android). Sem isso a Amazon não emite
# código para aparelho; é o mesmo desenho do login device do Tidal,
# que também usa a identificação do cliente oficial.
DEVICE_TYPE = "A1DL2DVDQVK3Q"
ASSOC_HANDLE = "amzn_tiburon_na"
APP_NAME = "Amazon Music"
APP_VERSION = "22.15.12"

# Região (domínio) -> (locale, marketplace_id ou "" quando a referência
# não manda marketplace na URL: América do Norte e Austrália).
_REGIOES_OAUTH: dict[str, tuple[str, str]] = {
    "com.br": ("pt_BR", "A2Q3Y263D00KWC"),
    "com": ("en_US", ""),
    "ca": ("en_CA", ""),
    "com.mx": ("es_MX", ""),
    "co.uk": ("en_GB", "A1F83G8C2ARO7P"),
    "de": ("de_DE", "A1PA6795UKMFR9"),
    "fr": ("fr_FR", "A13V1IB3VIYZZH"),
    "es": ("es_ES", "A1RKKUPIHCS9HS"),
    "it": ("it_IT", "APJ6JRA9NG5V4"),
    "co.jp": ("ja_JP", "A1VC38T7YXB528"),
    "com.au": ("en_AU", ""),
    "in": ("hi_IN", "A21TJRUUN4KGV"),
}

Transporte = Callable[[str, dict[str, Any]], tuple[int, dict[str, Any]]]


@dataclass
class FluxoOAuth:
    """Tentativa de login em andamento: verifier e serial são segredo."""

    regiao: str
    serial: str
    code_verifier: str
    url: str


def _verifier() -> str:
    return base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii").rstrip("=")


def _challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")


def _serial() -> str:
    # A referência prefixa um nome de modelo ao serial aleatório.
    return "PIXEL5" + secrets.token_hex(16).upper()


def _client_id(serial: str) -> str:
    return f"{serial}#{DEVICE_TYPE}".encode().hex()


def iniciar(regiao: str = "com.br") -> FluxoOAuth:
    """Monta a URL de login para abrir no navegador."""
    regiao = regiao if regiao in _REGIOES_OAUTH else "com.br"
    locale, marketplace = _REGIOES_OAUTH[regiao]
    serial = _serial()
    verifier = _verifier()
    # A página de login é sempre no domínio .com na referência; a
    # região entra por locale/marketplace e no registro do aparelho.
    params = {
        "openid.pape.max_auth_age": "0",
        "openid.identity": "http://specs.openid.net/auth/2.0/identifier_select",
        "accountStatusPolicy": "P1",
        "language": locale,
        "openid.return_to": "https://www.amazon.com/ap/maplanding",
        "openid.assoc_handle": ASSOC_HANDLE,
        "openid.oa2.response_type": "code",
        "openid.mode": "checkid_setup",
        "openid.ns.pape": "http://specs.openid.net/extensions/pape/1.0",
        "openid.oa2.code_challenge_method": "S256",
        "openid.ns.oa2": "http://www.amazon.com/ap/ext/oauth/2",
        "openid.oa2.code_challenge": _challenge(verifier),
        "openid.oa2.scope": "device_auth_access",
        "openid.claimed_id": "http://specs.openid.net/auth/2.0/identifier_select",
        "openid.oa2.client_id": f"device:{_client_id(serial)}",
        "disableLoginPrepopulate": "0",
        "openid.ns": "http://specs.openid.net/auth/2.0",
        "forceMobileLayout": "true",
    }
    if marketplace:
        params["marketPlaceId"] = marketplace
    url = f"https://www.amazon.com/ap/signin?{urlencode(params)}"
    return FluxoOAuth(regiao=regiao, serial=serial, code_verifier=verifier, url=url)


def extrair_codigo(url_colada: str) -> str:
    """URL final colada -> authorization code; erro claro sem ecoar.

    A colagem no terminal pode partir a URL com espaços e quebras de
    linha ou entregar a URL codificada; tudo isso é limpo antes de
    procurar o código, que é a única parte aproveitada da URL.
    """
    texto = "".join((url_colada or "").split()).strip('"').strip("'")
    if texto.lower().startswith(("https%3a", "http%3a")):
        texto = unquote(texto)
    if not texto:
        raise AuthError("nada foi colado. Cole a URL completa da página final do login")
    if not texto.lower().startswith(("http://", "https://")):
        raise AuthError(
            "isso não é a URL final do login. Depois de entrar, o navegador "
            "cai numa página em branco (maplanding): copie a URL completa "
            "da barra de endereço e cole aqui"
        )
    partes = urlparse(texto)
    query = parse_qs(partes.query)
    if partes.fragment:
        for chave, valores in parse_qs(partes.fragment).items():
            query.setdefault(chave, valores)
    codigos = query.get("openid.oa2.authorization_code") or query.get("code") or []
    if not codigos or not codigos[0]:
        raise AuthError(
            "a URL colada não tem código de autorização. Copie a URL da "
            "página mostrada logo depois do login (maplanding), inteira, "
            "sem cortar o trecho depois do '?'"
        )
    return codigos[0]


def _post_json(url: str, corpo: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    try:
        resposta = httpx.post(url, json=corpo, timeout=30.0)
    except httpx.HTTPError as exc:
        raise AuthError(
            f"falha de rede ao falar com a Amazon ({type(exc).__name__}). "
            "Confira a conexão e tente de novo; alternativa: amdl login --cookie"
        ) from exc
    try:
        dados = resposta.json()
    except ValueError:
        dados = {}
    return resposta.status_code, dados if isinstance(dados, dict) else {}


def _erro_resposta(passo: str, status: int) -> AuthError:
    return AuthError(
        f"a Amazon recusou o {passo} (HTTP {status}). O fluxo OAuth de "
        "aparelho ainda não foi verificado na conta real; tente de novo "
        "ou use a alternativa documentada: amdl login --cookie"
    )


def registrar(
    fluxo: FluxoOAuth,
    codigo: str,
    *,
    transporte: Transporte | None = None,
) -> auth.Sessao:
    """Troca o código por tokens registrando o aparelho."""
    corpo: dict[str, Any] = {
        "requested_token_type": [
            "bearer",
            "mac_dms",
            "website_cookies",
            "store_authentication_cookie",
        ],
        "cookies": {"website_cookies": [], "domain": f".amazon.{fluxo.regiao}"},
        "registration_data": {
            "domain": "Device",
            "app_version": APP_VERSION,
            "device_serial": fluxo.serial,
            "device_type": DEVICE_TYPE,
            "device_name": f"amazon-music-ultra {secrets.token_hex(4)} Android Device (MP3)",
            "os_version": "11",
            "software_version": "523160014",
            "device_model": "Pixel 5",
            "app_name": APP_NAME,
        },
        "auth_data": {
            "client_id": _client_id(fluxo.serial),
            "authorization_code": codigo,
            "code_verifier": fluxo.code_verifier,
            "code_algorithm": "SHA-256",
            "client_domain": "DeviceLegacy",
        },
        "requested_extensions": ["device_info", "customer_info"],
    }
    status, dados = (transporte or _post_json)(
        f"https://api.amazon.{fluxo.regiao}/auth/register", corpo
    )
    if status != 200:
        raise _erro_resposta("registro do aparelho", status)
    resposta = dados.get("response")
    sucesso = resposta.get("success") if isinstance(resposta, dict) else None
    tokens = sucesso.get("tokens") if isinstance(sucesso, dict) else None
    bearer = tokens.get("bearer") if isinstance(tokens, dict) else None
    # Sem coerção: null/false/número não viram token "None"/"False".
    access = bearer.get("access_token") if isinstance(bearer, dict) else None
    refresh = bearer.get("refresh_token") if isinstance(bearer, dict) else None
    if not (isinstance(access, str) and access) or not (
        isinstance(refresh, str) and refresh
    ):
        raise AuthError(
            "a Amazon respondeu ao registro sem os tokens esperados "
            "(formato ainda não verificado na conta real). Nada foi "
            "guardado; alternativa: amdl login --cookie"
        )
    assert isinstance(tokens, dict) and isinstance(bearer, dict)
    try:
        expira_em = int(time.time()) + int(bearer.get("expires_in", 0))
    except (TypeError, ValueError):
        expira_em = None
    cookies_site: list[tuple[str, str]] = []
    for item in tokens.get("website_cookies") or []:
        if isinstance(item, dict) and item.get("Name"):
            cookies_site.append((str(item["Name"]), str(item.get("Value", "")).replace('"', "")))
    mac_dms = tokens.get("mac_dms", {})
    assert isinstance(sucesso, dict)
    extensoes = sucesso.get("extensions", {})
    cliente = extensoes.get("customer_info", {}) if isinstance(extensoes, dict) else {}
    return auth.Sessao(
        cookie="; ".join(f"{nome}={valor}" for nome, valor in cookies_site),
        nomes=[nome for nome, _valor in cookies_site],
        regiao=fluxo.regiao,
        origem="oauth",
        metodo="oauth",
        access_token=access,
        refresh_token=refresh,
        token_expira_em=expira_em,
        device_serial=fluxo.serial,
        adp_token=str(mac_dms.get("adp_token", "")) if isinstance(mac_dms, dict) else "",
        device_private_key=(
            str(mac_dms.get("device_private_key", "")) if isinstance(mac_dms, dict) else ""
        ),
        cliente_nome=str(cliente.get("name", "")) if isinstance(cliente, dict) else "",
    )


def renovar(
    sessao: auth.Sessao,
    *,
    transporte: Transporte | None = None,
    forcar: bool = False,
) -> auth.Sessao:
    """Renova o access token com o refresh token, se vencido."""
    if sessao.metodo != "oauth" or not sessao.refresh_token:
        raise AuthError("sem refresh token OAuth guardado: rode `amdl login`")
    vencido = sessao.token_expira_em is None or sessao.token_expira_em <= int(time.time())
    if not forcar and not vencido:
        return sessao
    corpo: dict[str, Any] = {
        "app_name": APP_NAME,
        "app_version": APP_VERSION,
        "source_token": sessao.refresh_token,
        "requested_token_type": "access_token",
        "source_token_type": "refresh_token",
    }
    status, dados = (transporte or _post_json)(
        f"https://api.amazon.{sessao.regiao or 'com.br'}/auth/token", corpo
    )
    novo = dados.get("access_token")
    if status != 200 or not (isinstance(novo, str) and novo):
        raise _erro_resposta("renovação do token", status)
    sessao.access_token = novo
    try:
        sessao.token_expira_em = int(time.time()) + int(dados.get("expires_in", 0))
    except (TypeError, ValueError):
        sessao.token_expira_em = None
    return sessao


def garantir_sessao(
    pasta: str | None = None,
    *,
    transporte: Transporte | None = None,
) -> auth.Sessao:
    """Sessão pronta para uso autenticado: renova OAuth vencido e grava.

    É o ponto que os comandos que usam a conta chamam; consultas
    locais de estado (``auth``/``doctor``/home) não tocam a rede.
    """
    sessao = auth.carregar_sessao(pasta)
    if sessao.metodo == "oauth" and sessao.refresh_token:
        vencido = (
            sessao.token_expira_em is None or sessao.token_expira_em <= int(time.time())
        )
        if vencido:
            refresh_lido = sessao.refresh_token
            serial_lido = sessao.device_serial
            renovar(sessao, transporte=transporte)
            # Login mais recente gravado durante a chamada vence: só
            # grava a renovação se o disco ainda tem a sessão lida.
            atual = auth.carregar_sessao(pasta)
            if atual.refresh_token != refresh_lido or atual.device_serial != serial_lido:
                return atual
            auth.salvar_sessao(sessao, pasta)
    return sessao
