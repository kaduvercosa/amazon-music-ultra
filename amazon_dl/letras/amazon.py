"""Letra do Amazon Music (xray) -> linhas sincronizadas e .lrc.

Resposta da referência: ``lyricsResponseList[0]`` com
``lyricsResponseCode`` (``1002`` achou, ``2001`` não achou) e
``lyrics.lines`` (``startTime`` em ms + ``text``; pode vir como dict).
Formato diferente do conferido degrada para "sem letra" em vez de
gravar letra errada.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class LinhaLetra:
    texto: str
    inicio_ms: int | None = None


@dataclass
class Letra:
    linhas: list[LinhaLetra] = field(default_factory=list)

    @property
    def sincronizada(self) -> bool:
        return any(linha.inicio_ms is not None for linha in self.linhas)

    def texto_puro(self) -> str:
        return "\n".join(linha.texto for linha in self.linhas)

    def lrc(self) -> str:
        """Conteúdo .lrc; vazio quando a letra não é sincronizada."""
        if not self.sincronizada:
            return ""
        saida = []
        for linha in self.linhas:
            if linha.inicio_ms is None:
                continue
            total_segundos = linha.inicio_ms // 1000
            minutos, segundos = divmod(total_segundos, 60)
            centesimos = (linha.inicio_ms % 1000) // 10
            saida.append(f"[{minutos:02}:{segundos:02}.{centesimos:02}]{linha.texto}")
        return "\n".join(saida)


def parse_letra(resposta: dict[str, Any]) -> Letra:
    """Resposta do xray (já o item da lista) -> Letra; vazia se não houver."""
    if not isinstance(resposta, dict):
        return Letra()
    codigo = str(resposta.get("lyricsResponseCode") or "")
    if codigo and codigo != "1002":
        return Letra()
    carga = resposta.get("lyrics")
    if not isinstance(carga, dict):
        return Letra()
    brutas = carga.get("lines")
    if isinstance(brutas, dict):
        brutas = list(brutas.values())
    linhas: list[LinhaLetra] = []
    if isinstance(brutas, list):
        for item in brutas:
            if not isinstance(item, dict):
                continue
            texto = str(item.get("text") or "").strip()
            if not texto:
                continue
            inicio = item.get("startTime")
            try:
                inicio_ms = int(inicio) if inicio is not None else None
            except (TypeError, ValueError):
                inicio_ms = None
            linhas.append(LinhaLetra(texto=texto, inicio_ms=inicio_ms))
    if not linhas:
        puro = carga.get("text") or carga.get("plainText") or carga.get("displayText")
        if isinstance(puro, str) and puro.strip():
            linhas = [
                LinhaLetra(texto=linha.strip())
                for linha in puro.strip().splitlines()
                if linha.strip()
            ]
    return Letra(linhas=linhas)
