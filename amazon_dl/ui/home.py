"""Home/ajuda: só comandos e rótulos antes de ':' coloridos (accent).

Regra do Eduardo (2026-12-13): explicações na cor padrão do terminal.
Sem cor (NO_COLOR/pipe), sai texto puro igual nos três programas.
"""

from __future__ import annotations

import os
import sys

COMANDOS: list[tuple[str, str]] = [
    ("dl <url|asin>", "baixar faixa, álbum ou playlist"),
    ("search <termo>", "buscar no catálogo"),
    ("sync-playlist <url>", "sincronizar playlist com a biblioteca"),
    ("import-playlist <arquivo>", "importar playlist de arquivo"),
    ("lucky <termo>", "baixar o primeiro resultado da busca"),
    ("artists", "artistas da biblioteca"),
    ("watch", "acompanhar novidades"),
    ("retry", "retomar downloads incompletos"),
    ("tags <pasta>", "retag retroativo"),
    ("lyrics <pasta>", "letras retroativas"),
    ("duplicates <pasta>", "duplicatas na biblioteca"),
    ("cleanup <pasta>", "limpeza da biblioteca"),
    ("organize <pasta>", "organizar pastas/nomes"),
    ("library", "biblioteca local"),
    ("stats", "estatísticas da biblioteca"),
    ("scan <pasta>", "varrer pasta para o catálogo local"),
    ("inspect <arquivo>", "inspecionar arquivo de áudio"),
    ("config show|get|set|reset", "configuração (reset: assistente)"),
    ("doctor", "diagnóstico do ambiente"),
    ("login / logout", "sessão da conta Amazon (cookie oculto)"),
    ("perfil / perfis", "perfis de configuração"),
    ("completion", "completar comandos no shell"),
    ("atalho", "atalho do iOS/a-Shell"),
]


def _cor_ligada() -> bool:
    return sys.stdout.isatty() and "NO_COLOR" not in os.environ


def home_texto(accent: str = "36") -> str:
    linhas = ["amazon-music-ultra", ""]
    for comando, explicacao in COMANDOS:
        rotulo = f"{comando}:"
        if _cor_ligada():
            rotulo = f"\x1b[{accent}m{rotulo}\x1b[0m"
        linhas.append(f"  {rotulo} {explicacao}")
    return "\n".join(linhas)
