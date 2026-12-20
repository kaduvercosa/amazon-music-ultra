"""Desenho único da família ultra, ligado ao accent do config.

Mesma regra dos irmãos: painel de até 72 colunas com conteúdo dentro,
pares ``Rótulo: valor`` com rótulo em accent e valor/explicação na cor
padrão, um respiro entre blocos, ``NO_COLOR`` sem ANSI. A implementação
mora no ultra-core; aqui só ligamos terminal/accent do programa.
"""

from __future__ import annotations

import os
import sys
from typing import Any

from ultra_core.ui import TerminalUI
from ultra_core.ui.apresentacao import Apresentacao, juntar_blocos
from ultra_core.ui.cor import Accent, detectar_cor


def terminal(accent_color: str = "") -> TerminalUI:
    cor = detectar_cor(os.environ, sys.argv)
    return TerminalUI(accent=Accent.de_texto(accent_color, cor=cor))


def apresentacao(accent_color: str = "", *, largura: int | None = None) -> Apresentacao:
    return Apresentacao(terminal(accent_color), largura=largura)


def emitir(accent_color: str, *blocos: Any) -> None:
    texto = juntar_blocos(*blocos)
    if texto:
        print(texto)
