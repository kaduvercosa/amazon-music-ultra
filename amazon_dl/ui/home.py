"""Home/ajuda no desenho único: painéis agrupados, sessão e início rápido.

Regra do Eduardo (2026-12-13): só comandos e rótulos antes de ':' em
accent_color; explicações na cor padrão do terminal. Sem cor
(NO_COLOR/pipe), sai texto puro. A home mostra o estado real local
(login guardado ou não, pasta, qualidade pedida) sem tocar a rede.
"""

from __future__ import annotations

from amazon_dl import __version__
from amazon_dl.ui.apresentacao import apresentacao

GRUPOS: list[tuple[str, list[tuple[str, str]]]] = [
    (
        "Conta",
        [
            ("login", "entrar pelo navegador (OAuth, passo a passo guiado)"),
            ("auth / user / me", "estado do login guardado, sem expor segredo"),
            ("logout", "apagar a sessão guardada neste aparelho"),
            ("config reset", "assistente de primeira configuração"),
            ("doctor", "diagnóstico (login, Widevine, ultra-core, pasta)"),
        ],
    ),
    (
        "Baixar e buscar",
        [
            ("dl <url|asin>", "baixar faixa, álbum ou playlist"),
            ("search <termo>", "buscar no catálogo (-t tipo, -n limite)"),
            ("lucky <termo>", "baixar o primeiro resultado da busca"),
            ("sync-playlist <url>", "sincronizar playlist com a biblioteca"),
            ("sync-favorites", "sincronizar favoritos da conta"),
            ("import-playlist <arquivo>", "importar playlist de arquivo/lista"),
            ("export-playlist <url>", "exportar manifesto Ultra Playlist"),
            ("artists", "artistas da biblioteca / da conta"),
            ("watch", "acompanhar novidades"),
            ("retry [pasta]", "retomar downloads incompletos"),
            ("fila", "fila de links (adicionar/listar/repetir/limpar)"),
        ],
    ),
    (
        "Biblioteca local",
        [
            ("tags [pasta]", "retag retroativo (offline, multi-tags, relatório)"),
            ("lyrics [pasta]", "letras retroativas (.lrc e embutidas)"),
            ("duplicates [pasta]", "duplicatas por conteúdo"),
            ("cleanup [pasta]", "limpeza (simula; --apagar remove)"),
            ("organize [pasta]", "organizar pastas/nomes pelas tags"),
            ("library / stats / scan", "biblioteca local, estatísticas, varredura"),
            ("inspect <arquivo|pasta>", "inspecionar áudio (qualidade real, tags)"),
            ("sync-db [pasta]", "sincronizar o índice local"),
        ],
    ),
    (
        "Programa",
        [
            ("config show|get|set|path", "configuração (completar/preferencias também)"),
            ("perfil / perfis", "perfis de configuração separados"),
            ("completion bash|zsh|fish", "completar comandos no shell"),
            ("update --check", "verificar se há versão nova"),
            ("atalho", "atalho do iOS/a-Shell"),
        ],
    ),
]

COMANDOS: list[tuple[str, str]] = [item for _grupo, itens in GRUPOS for item in itens]


def home_texto(
    accent: str = "",
    *,
    logado: bool | None = None,
    pasta: str = "",
    qualidade: str = "",
    regiao: str = "",
    largura: int | None = None,
) -> str:
    ap = apresentacao(accent, largura=largura)
    blocos: list[list[str]] = []
    sessao: list[tuple[str, str]] = []
    if logado is not None:
        sessao.append(
            ("Login", "sessão guardada neste aparelho" if logado else "sem login — rode: amdl login")
        )
    if regiao:
        sessao.append(("Região", regiao))
    if qualidade:
        sessao.append(("Qualidade pedida", qualidade))
    if pasta:
        sessao.append(("Pasta", pasta))
    blocos.append(
        ap.painel(
            f"amazon-music-ultra {__version__}",
            pares=sessao,
            linhas=[
                "Downloader de terminal para o Amazon Music (HD/Ultra HD),",
                "irmão do qobuz-dl-ultra e do tidal-dl-ultra.",
            ],
        )
    )
    blocos.append(
        ap.painel(
            "Início rápido",
            linhas=[
                "1. amdl login: abre a URL, você entra no navegador e cola a URL final",
                "2. amdl dl <url do álbum/faixa/playlist>: baixa",
                "3. amdl doctor: confere login, Widevine e pasta",
                "Sem conta à mão: amdl config reset configura e pula o login.",
            ],
        )
    )
    for grupo, itens in GRUPOS:
        blocos.append(ap.painel(grupo, linhas=[f"{cmd}: {desc}" for cmd, desc in itens]))
    blocos.append(
        ap.painel(
            "Ajuda",
            linhas=[
                "amdl <comando> --help: opções e exemplo de cada comando",
                "amdl login --help: login OAuth e alternativa por cookie, passo a passo",
                "docs/LOGIN.md e docs/COMANDOS.md: referência completa",
            ],
        )
    )
    from ultra_core.ui.apresentacao import juntar_blocos

    return juntar_blocos(*blocos)
