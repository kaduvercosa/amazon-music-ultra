"""Login Amazon: sessão da própria conta, guardada localmente.

Login principal é o OAuth de aparelho (``amazon_dl.api.oauth``, desenho
dos projetos de referência): URL no navegador, colagem da URL final,
tokens guardados e renovação sozinha. O cookie da sessão do navegador
continua como alternativa documentada (``amdl login --cookie``). Nunca
senha, em ``credentials.json`` com permissão restrita (0600, gravação
atômica).

Valida de verdade, offline: formato do cabeçalho colado (com/sem
``Cookie:``, aspas, espaços), arquivo ``cookies.txt`` Netscape filtrando
só domínios amazon.* e recusando vencido, e presença de nomes de cookie
de sessão conhecidos (detectar colagem errada). A validação contra a conta é a própria chamada assinada de
metadados/manifesto (``amazon_dl.api.cliente``): ``validar`` só confere
que há sessão guardada; erro de conta aparece na primeira chamada, com
o código que a Amazon devolver.
"""

from __future__ import annotations

import json
import os
import stat
import tempfile
import time
from dataclasses import dataclass, field

from amazon_dl.configuracao import paths
from amazon_dl.nucleo.exceptions import AuthError

REGIOES: dict[str, str] = {
    "com.br": "Brasil (music.amazon.com.br)",
    "com": "Estados Unidos (music.amazon.com)",
    "co.uk": "Reino Unido (music.amazon.co.uk)",
    "de": "Alemanha (music.amazon.de)",
    "fr": "França (music.amazon.fr)",
    "es": "Espanha (music.amazon.es)",
    "it": "Itália (music.amazon.it)",
    "ca": "Canadá (music.amazon.ca)",
    "co.jp": "Japão (music.amazon.co.jp)",
    "com.au": "Austrália (music.amazon.com.au)",
    "in": "Índia (music.amazon.in)",
    "com.mx": "México (music.amazon.com.mx)",
}

_COOKIES_SESSAO = ("session-id", "session-token", "at-main", "x-main", "sess-at-main")
_PREFIXOS_SESSAO = ("ubid-", "at-", "x-")


@dataclass
class Sessao:
    cookie: str = ""
    nomes: list[str] = field(default_factory=list)
    regiao: str = ""
    origem: str = "colado"
    expira_em: int | None = None
    # OAuth de aparelho (metodo="oauth"); vazio no login por cookie.
    metodo: str = "cookie"
    access_token: str = ""
    refresh_token: str = ""
    token_expira_em: int | None = None
    device_serial: str = ""
    adp_token: str = ""
    device_private_key: str = ""
    cliente_nome: str = ""
    # Preenchido na primeira autorização do aparelho (authorizeDevice);
    # sessão guardada antes disso simplesmente não tem o campo.
    customer_id: str = ""

    @property
    def tem_cookie_de_sessao(self) -> bool:
        return any(
            nome in _COOKIES_SESSAO or nome.startswith(_PREFIXOS_SESSAO) for nome in self.nomes
        )

    @property
    def vencida(self) -> bool:
        return self.expira_em is not None and self.expira_em < int(time.time())


def normalizar_cookie(bruto: str) -> Sessao:
    """Cabeçalho colado -> Sessao; erro claro nomeando o problema."""
    texto = (bruto or "").strip()
    if not texto:
        raise AuthError(
            "nada foi colado. Cole o cabeçalho Cookie inteiro da sessão "
            "(começa com algo como 'session-id=...; ubid-main=...')"
        )
    if texto.startswith(("http://", "https://")):
        raise AuthError(
            "isso é uma URL, não o cookie. Cole o valor do cabeçalho "
            "Cookie (nome=valor; nome=valor), não o endereço da página"
        )
    if texto[0] in "{[":
        raise AuthError(
            "isso parece JSON, não o cookie. Cole nome=valor; nome=valor "
            "(ou use --arquivo cookies.txt)"
        )
    if texto.lower().startswith("cookie:"):
        texto = texto.split(":", 1)[1].strip()
    texto = texto.strip().strip('"').strip("'").strip()
    pares: list[tuple[str, str]] = []
    vistos: set[str] = set()
    for parte in texto.replace("\n", ";").split(";"):
        parte = parte.strip()
        if not parte:
            continue
        if "=" not in parte:
            raise AuthError(
                "trecho sem '=' no cookie colado (valor não exibido). "
                "Esperado: nome=valor; nome=valor; ..."
            )
        nome, valor = parte.split("=", 1)
        nome, valor = nome.strip(), valor.strip()
        if not nome or any(c.isspace() for c in nome):
            raise AuthError(
                "nome de cookie inválido no material colado (valor não "
                "exibido). Cole o cabeçalho Cookie inteiro, sem editar"
            )
        if nome not in vistos:
            vistos.add(nome)
            pares.append((nome, valor))
    if not pares:
        raise AuthError("nenhum par nome=valor encontrado no material colado")
    return Sessao(
        cookie="; ".join(f"{nome}={valor}" for nome, valor in pares),
        nomes=[nome for nome, _ in pares],
    )


def ler_cookies_txt(caminho: str, regiao_forcada: str = "") -> Sessao:
    """cookies.txt Netscape exportado do navegador -> Sessao (só amazon.*)."""
    caminho = os.path.expanduser(caminho or "")
    if not caminho or not os.path.isfile(caminho):
        raise AuthError(f"arquivo de cookies não encontrado: {caminho or '(vazio)'}")
    pares: list[tuple[str, str]] = []
    vistos: set[str] = set()
    regiao = ""
    expira: int | None = None
    with open(caminho, encoding="utf-8", errors="replace") as fh:
        for linha in fh:
            linha = linha.rstrip("\n")
            if linha.startswith("#HttpOnly_"):
                linha = linha[len("#HttpOnly_") :]
            elif not linha or linha.startswith("#"):
                continue
            campos = linha.split("\t")
            if len(campos) < 7:
                continue
            dominio = campos[0].strip().lstrip(".").lower()
            if "amazon." not in dominio:
                continue
            if regiao_forcada and not dominio.endswith("amazon." + regiao_forcada):
                continue
            nome = campos[5].strip()
            if not nome or nome in vistos:
                continue
            vistos.add(nome)
            pares.append((nome, campos[6].strip()))
            if not regiao and "amazon." in dominio:
                regiao = dominio.split("amazon.", 1)[1].split("/")[0]
            # Só cookie de sessão vencido invalida o login; cookie
            # auxiliar expirado não bloqueia sessão válida.
            if nome in _COOKIES_SESSAO or nome.startswith(_PREFIXOS_SESSAO):
                try:
                    validade = int(campos[4])
                except ValueError:
                    validade = 0
                if validade > 0 and (expira is None or validade < expira):
                    expira = validade
    if not pares:
        raise AuthError(
            "nenhum cookie da Amazon no arquivo. Exporte estando logado "
            "no music.amazon da sua região e tente de novo"
        )
    sessao = Sessao(
        cookie="; ".join(f"{nome}={valor}" for nome, valor in pares),
        nomes=[nome for nome, _ in pares],
        regiao=regiao if regiao in REGIOES else "",
        origem="arquivo",
        expira_em=expira,
    )
    if sessao.vencida:
        raise AuthError(
            "os cookies do arquivo estão vencidos. Faça login de novo no "
            "navegador, exporte outra vez e repita o comando"
        )
    return sessao


def _caminho(pasta: str | None = None) -> str:
    # Documents/.amazon-music-ultra no iOS/a-Shell (configuracao/paths.py).
    return paths.caminho_credenciais(pasta)


def salvar_sessao(sessao: Sessao, pasta: str | None = None) -> str:
    destino = _caminho(pasta)
    pasta_destino = os.path.dirname(destino)
    os.makedirs(pasta_destino, mode=0o700, exist_ok=True)
    dados = {
        "cookie": sessao.cookie,
        "regiao": sessao.regiao,
        "origem": sessao.origem,
        "metodo": sessao.metodo,
        "access_token": sessao.access_token,
        "refresh_token": sessao.refresh_token,
        "token_expira_em": sessao.token_expira_em,
        "device_serial": sessao.device_serial,
        "adp_token": sessao.adp_token,
        "device_private_key": sessao.device_private_key,
        "cliente_nome": sessao.cliente_nome,
        "customer_id": sessao.customer_id,
        "guardado_em": int(time.time()),
    }
    fd, temporario = tempfile.mkstemp(dir=pasta_destino, prefix=".credentials-", suffix=".tmp")
    try:
        fchmod = getattr(os, "fchmod", None)
        if fchmod is not None:
            fchmod(fd, stat.S_IRUSR | stat.S_IWUSR)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fd = -1
            json.dump(dados, fh)
        os.replace(temporario, destino)
    except BaseException:
        if fd >= 0:
            os.close(fd)
        if os.path.exists(temporario):
            os.remove(temporario)
        raise
    return destino


def salvar_cookie(cookie: str, pasta: str | None = None) -> str:
    return salvar_sessao(normalizar_cookie(cookie), pasta)


def _ler_dados(pasta: str | None = None) -> dict[str, object]:
    caminho = _caminho(pasta)
    if not os.path.isfile(caminho):
        return {}
    try:
        with open(caminho, encoding="utf-8") as fh:
            dados = json.load(fh)
        return dados if isinstance(dados, dict) else {}
    except (OSError, ValueError):
        return {}


def carregar_cookie(pasta: str | None = None) -> str:
    return str(_ler_dados(pasta).get("cookie", ""))


def carregar_sessao(pasta: str | None = None) -> Sessao:
    dados = _ler_dados(pasta)
    cookie = str(dados.get("cookie", ""))
    expira = dados.get("token_expira_em")
    return Sessao(
        cookie=cookie,
        nomes=[p.split("=", 1)[0].strip() for p in cookie.split(";") if "=" in p],
        regiao=str(dados.get("regiao", "")),
        origem=str(dados.get("origem", "")),
        metodo=str(dados.get("metodo", "") or ("cookie" if cookie else "")),
        access_token=str(dados.get("access_token", "")),
        refresh_token=str(dados.get("refresh_token", "")),
        token_expira_em=expira if isinstance(expira, int) else None,
        device_serial=str(dados.get("device_serial", "")),
        adp_token=str(dados.get("adp_token", "")),
        device_private_key=str(dados.get("device_private_key", "")),
        cliente_nome=str(dados.get("cliente_nome", "")),
        customer_id=str(dados.get("customer_id", "")),
    )


def tem_login(pasta: str | None = None) -> bool:
    sessao = carregar_sessao(pasta)
    return bool(sessao.cookie or sessao.refresh_token or sessao.access_token)


def estado_login(pasta: str | None = None) -> dict[str, object]:
    """Estado para doctor/home, sem nunca expor o valor do cookie."""
    dados = _ler_dados(pasta)
    sessao = carregar_sessao(pasta)
    if not (sessao.cookie or sessao.refresh_token or sessao.access_token):
        return {"logado": False}
    return {
        "logado": True,
        "metodo": sessao.metodo,
        "cookies": len(sessao.nomes),
        "tem_cookie_de_sessao": sessao.tem_cookie_de_sessao,
        "tem_refresh_token": bool(sessao.refresh_token),
        "token_expira_em": sessao.token_expira_em,
        "cliente_nome": sessao.cliente_nome,
        "regiao": sessao.regiao,
        "origem": sessao.origem,
        "guardado_em": dados.get("guardado_em"),
        "arquivo": _caminho(pasta),
    }


def logout(pasta: str | None = None) -> bool:
    caminho = _caminho(pasta)
    if os.path.isfile(caminho):
        os.remove(caminho)
        return True
    return False


def validar(pasta: str | None = None) -> None:
    if not tem_login(pasta):
        raise AuthError(
            "sem login: rode `amdl login` e siga o passo a passo "
            "(abre a URL de login no navegador e cola a URL final)"
        )
    # Há sessão: quem valida contra a conta é a chamada assinada do
    # cliente (metadados/manifesto), não um endpoint inventado aqui.
