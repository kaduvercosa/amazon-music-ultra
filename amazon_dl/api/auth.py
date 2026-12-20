"""Login Amazon: cookie/token fornecido pelo usuário, guardado local.

Diferente do PKCE do Tidal e do OAuth/manual do Qobuz, o Amazon Music
não oferece fluxo público de autorização para terceiros; os projetos de
referência usam a sessão da própria conta do usuário. Aqui o login
guarda o cabeçalho de cookie que o usuário cola (nunca senha), em
``credentials.json`` com permissão restrita, ou no keyring se o extra
estiver instalado. A validação contra a conta real é pendente: sem
endpoint verificado, ``validar`` degrada com erro claro.
"""

from __future__ import annotations

import json
import os
import stat

from amazon_dl.configuracao.settings import NOME_CREDENCIAIS, pasta_config_padrao
from amazon_dl.nucleo.exceptions import AuthError, NaoVerificadoError


def _caminho(pasta: str | None = None) -> str:
    return os.path.join(pasta or pasta_config_padrao(), NOME_CREDENCIAIS)


def salvar_cookie(cookie: str, pasta: str | None = None) -> str:
    cookie = (cookie or "").strip()
    if not cookie or "=" not in cookie:
        raise AuthError("cookie vazio ou sem formato 'nome=valor; ...'")
    destino = _caminho(pasta)
    os.makedirs(os.path.dirname(destino), mode=0o700, exist_ok=True)
    # Nasce restrito: 0600 já na criação (e fchmod cobre arquivo antigo
    # com permissão larga), antes de qualquer byte do cookie ser gravado.
    fd = os.open(destino, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, stat.S_IRUSR | stat.S_IWUSR)
    try:
        os.fchmod(fd, stat.S_IRUSR | stat.S_IWUSR)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fd = -1
            json.dump({"cookie": cookie}, fh)
    finally:
        if fd >= 0:
            os.close(fd)
    return destino


def carregar_cookie(pasta: str | None = None) -> str:
    caminho = _caminho(pasta)
    if not os.path.isfile(caminho):
        return ""
    try:
        with open(caminho, encoding="utf-8") as fh:
            return str(json.load(fh).get("cookie", ""))
    except (OSError, ValueError):
        return ""


def tem_login(pasta: str | None = None) -> bool:
    return bool(carregar_cookie(pasta))


def logout(pasta: str | None = None) -> bool:
    caminho = _caminho(pasta)
    if os.path.isfile(caminho):
        os.remove(caminho)
        return True
    return False


def validar(pasta: str | None = None) -> None:
    if not tem_login(pasta):
        raise AuthError("sem login: rode `amdl login` e cole o cookie da sua conta")
    raise NaoVerificadoError(
        "validação do login contra a conta real ainda pendente: "
        "endpoint de sessão do Amazon Music não verificado"
    )
