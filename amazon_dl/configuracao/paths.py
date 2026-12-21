"""Caminhos estáveis no iOS/a-Shell e descoberta do ``.wvd`` do usuário.

Mesmo desenho do ``paths.py`` do qobuz-dl-ultra: no a-Shell o ``$HOME``
do Python é a raiz do container do app, um nível acima de
``Documents``, e só ``~/Documents`` é gravável de forma estável. Por
isso config e credenciais moram em ``Documents/.amazon-music-ultra``
e um ``.wvd`` existente colocado pelo usuário em ``Documents`` (ou
numa subpasta combinada) é descoberto e registrado sozinho, sem ele
precisar digitar caminho nenhum.

O programa nunca cria, gera, extrai nem embute credencial Widevine:
um ``.wvd`` válido é credencial de aparelho provisionado e não nasce
do login da Amazon. Aqui só se localiza o arquivo que o usuário já
colocou no aparelho; o conteúdo nunca é lido para exibição nem sai
do aparelho (docs/WIDEVINE.md).
"""

from __future__ import annotations

import os
import sys

NOME_PASTA_CONFIG = ".amazon-music-ultra"
NOME_CONFIG = "config.ini"
NOME_CREDENCIAIS = "credentials.json"
ENV_CONFIG_DIR = "AMAZON_MUSIC_ULTRA_CONFIG_DIR"
ENV_DOCUMENTS = "AMAZON_MUSIC_ULTRA_DOCUMENTS"

# Subpastas de Documents onde um .wvd colocado pelo usuário é
# procurado, nesta ordem, antes das demais subpastas imediatas.
_SUBPASTAS_WVD = (
    NOME_PASTA_CONFIG,
    "amazon-music-ultra",
    "widevine",
    "Widevine",
    ".widevine",
    "cdm",
    "CDM",
)
# Pastas de download nunca são varridas: são grandes e um .wvd lá
# dentro seria acidente, não intenção.
_PASTAS_IGNORADAS = {"amazon music downloads", "amazon downloads", "downloads"}
# Nomes preferidos quando há mais de um .wvd na mesma pasta.
_NOMES_PREFERIDOS = ("device.wvd", "cdm.wvd", "widevine.wvd", "amazon.wvd")


def eh_ios() -> bool:
    return sys.platform in ("ios", "darwin") and os.path.isdir(
        os.path.expanduser("~/Documents")
    ) and "/Containers/Data/Application/" in os.path.expanduser("~")


def pasta_documents() -> str:
    """``~/Documents`` do aparelho (ou o override de ambiente).

    Fora do iOS devolve o mesmo ``~/Documents``: a descoberta do
    ``.wvd`` funciona igual no computador, só não encontra nada se a
    pasta não existir.
    """
    env = os.environ.get(ENV_DOCUMENTS, "").strip()
    if env:
        return os.path.normpath(os.path.expanduser(env))
    return os.path.normpath(os.path.expanduser("~/Documents"))


def pasta_config_padrao() -> str:
    env = os.environ.get(ENV_CONFIG_DIR)
    if env:
        return os.path.normpath(os.path.expanduser(env))
    if eh_ios():
        return os.path.join(pasta_documents(), NOME_PASTA_CONFIG)
    return os.path.join(os.path.expanduser("~"), ".config", "amazon-music-ultra")


def caminho_config(pasta: str | None = None) -> str:
    return os.path.join(pasta or pasta_config_padrao(), NOME_CONFIG)


def caminho_credenciais(pasta: str | None = None) -> str:
    return os.path.join(pasta or pasta_config_padrao(), NOME_CREDENCIAIS)


def default_download_folder() -> str:
    base = pasta_documents() if eh_ios() else os.path.expanduser("~")
    return os.path.join(base, "Amazon Music Downloads")


_MARCADOR_CONTAINER = "/Containers/Data/Application/"


def caminho_portatil_container_antigo(caminho: str) -> str | None:
    """``~/Documents/...`` se ``caminho`` é de um container iOS antigo.

    O UUID do container do app muda a cada reinstalação: um
    ``directory`` gravado como
    ``/private/var/mobile/Containers/Data/Application/<UUID-antigo>/Documents/...``
    não existe mais no aparelho, embora o mesmo sufixo
    ``Documents/...`` exista no container atual. Nesse caso devolve a
    forma portátil ``~/Documents/...`` (mesmo sufixo), para o config
    ser regravado uma vez e o aviso de destino indisponível sumir.

    Devolve ``None`` para todo o resto, sem tocar em nada: caminho do
    container atual, destino externo (iCloud/Arquivos, que também tem
    ``Documents`` no meio, mas não o marcador de container do app) --
    mesmo que esteja realmente indisponível --, container antigo sem
    o sufixo ``Documents/...`` e qualquer caminho fora do iOS.
    """
    if not eh_ios():
        return None
    bruto = (caminho or "").strip()
    if not os.path.isabs(bruto):
        return None
    expandido = os.path.normpath(bruto)
    if _MARCADOR_CONTAINER not in expandido:
        return None
    resto = expandido.split(_MARCADOR_CONTAINER, 1)[1]
    partes = resto.split(os.sep)
    # <UUID>/Documents[/...]: sem esse sufixo não é o mesmo destino.
    if len(partes) < 2 or partes[1] != "Documents":
        return None
    casa = os.path.normpath(os.path.expanduser("~"))
    if _MARCADOR_CONTAINER in casa:
        uuid_atual = casa.split(_MARCADOR_CONTAINER, 1)[1].split(os.sep)[0]
        if partes[0] == uuid_atual:
            return None  # container atual: caminho válido, não mexer
    sufixo = partes[2:]
    if sufixo:
        return "~/Documents/" + "/".join(sufixo)
    return "~/Documents"


def normalizar_caminho_ios(caminho: str) -> str:
    """``~/...``, relativo e absoluto no container sem ``/Documents``
    resolvem para dentro de ``~/Documents``; pasta externa
    (iCloud/Arquivos) fica intacta. Mesma regra dos irmãos
    (2026-12-15), vale para pasta de download e para o ``.wvd``.
    """
    bruto = (caminho or "").strip()
    if bruto == "~" or bruto.startswith("~/"):
        expandido = os.path.join(os.path.expanduser("~"), bruto[2:].lstrip("/"))
    elif "$PWD" in bruto:
        expandido = bruto.replace("$PWD", os.getcwd())
    else:
        expandido = os.path.expandvars(os.path.expanduser(bruto))
    if not os.path.isabs(expandido):
        base = pasta_documents() if eh_ios() else os.getcwd()
        expandido = os.path.join(base, expandido)
    expandido = os.path.normpath(expandido)
    if eh_ios():
        casa = os.path.normpath(os.path.expanduser("~"))
        documentos = os.path.join(casa, "Documents")
        marcador = _MARCADOR_CONTAINER
        if marcador in expandido and not (
            expandido == documentos or expandido.startswith(documentos + os.sep)
        ):
            resto = expandido.split(marcador, 1)[1]
            partes = resto.split(os.sep)[1:]
            if partes and partes[0] == "Documents":
                partes = partes[1:]
            expandido = os.path.normpath(os.path.join(documentos, *partes)) if partes else documentos
    return expandido


def _wvd_da_pasta(pasta: str) -> list[str]:
    """``.wvd`` regulares e não vazios de uma pasta, melhor primeiro.

    Nome conhecido primeiro, depois o mais recente; desempate pelo
    nome. Só metadados (nome/tamanho/data) são olhados, nunca o
    conteúdo do arquivo.
    """
    try:
        nomes = os.listdir(pasta)
    except OSError:
        return []
    achados: list[tuple[int, float, str, str]] = []
    for nome in nomes:
        if not nome.lower().endswith(".wvd"):
            continue
        caminho = os.path.join(pasta, nome)
        try:
            info = os.stat(caminho)
        except OSError:
            continue
        if not os.path.isfile(caminho) or info.st_size <= 0:
            continue
        minusculo = nome.lower()
        if minusculo in _NOMES_PREFERIDOS:
            ordem = _NOMES_PREFERIDOS.index(minusculo)
        elif minusculo.startswith("amazon"):
            ordem = len(_NOMES_PREFERIDOS)
        else:
            ordem = len(_NOMES_PREFERIDOS) + 1
        achados.append((ordem, -info.st_mtime, minusculo, caminho))
    achados.sort()
    return [caminho for _ordem, _mtime, _nome, caminho in achados]


def _pastas_candidatas(pasta_config: str | None) -> list[str]:
    documents = pasta_documents()
    pastas = [
        pasta_config or pasta_config_padrao(),
        os.path.join(documents, NOME_PASTA_CONFIG),
        os.path.join(documents, "amazon-music-ultra"),
        documents,
    ]
    pastas.extend(os.path.join(documents, sub) for sub in _SUBPASTAS_WVD[2:])
    # Demais subpastas imediatas de Documents, em ordem alfabética,
    # sem as de download nem as ocultas (a nossa já entrou acima).
    try:
        subpastas = sorted(os.listdir(documents), key=str.lower)
    except OSError:
        subpastas = []
    for nome in subpastas:
        if nome.startswith(".") or nome.lower() in _PASTAS_IGNORADAS:
            continue
        caminho = os.path.join(documents, nome)
        if os.path.isdir(caminho):
            pastas.append(caminho)
    unicas: list[str] = []
    vistos: set[str] = set()
    for pasta in pastas:
        chave = os.path.normpath(pasta)
        if chave not in vistos:
            vistos.add(chave)
            unicas.append(chave)
    return unicas


def descobrir_wvd(pasta_config: str | None = None) -> str:
    """Primeiro ``.wvd`` existente em Documents/subpastas, ou ``""``.

    Ordem: pasta de config/perfil, ``Documents/.amazon-music-ultra``,
    ``Documents/amazon-music-ultra``, raiz de ``Documents``,
    subpastas combinadas (widevine/cdm...) e as demais subpastas
    imediatas. Nunca desce na pasta de downloads nem lê conteúdo.
    """
    for pasta in _pastas_candidatas(pasta_config):
        achados = _wvd_da_pasta(pasta)
        if achados:
            return achados[0]
    return ""


def resolver_wvd(configurado: str, pasta_config: str | None = None) -> tuple[str, str]:
    """``(caminho, origem)`` do CDM a usar.

    Configurado e existente vence (origem ``"configurado"``).
    Configurado mas sumido, ou vazio, cai para a descoberta em
    Documents (origem ``"descoberto"``) -- mover o arquivo para
    Documents conserta sozinho, sem editar config. Nada achado:
    devolve o configurado como está, para o erro nomear o caminho.
    """
    bruto = (configurado or "").strip()
    if bruto:
        normalizado = normalizar_caminho_ios(bruto)
        if os.path.isfile(normalizado):
            return normalizado, "configurado"
    descoberto = descobrir_wvd(pasta_config)
    if descoberto:
        return descoberto, "descoberto"
    return bruto, ""
