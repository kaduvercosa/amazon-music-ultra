"""Orquestração de download sobre o pool do ultra-core.

Mesmo contrato dos irmãos: workers fixos + fila limitada (backpressure),
ordem preservada, exceção por item sem derrubar o lote, fatal/Ctrl+C
encerrando sem item novo começar, dry-run sem gravar nem disparar hook.
"""

from __future__ import annotations

import asyncio
import os
import shutil
from dataclasses import dataclass

from ultra_core.pool import run_pool

from amazon_dl.api.models import Faixa
from amazon_dl.configuracao.settings import Settings
from amazon_dl.nucleo.exceptions import DownloadError


@dataclass
class ResultadoItem:
    faixa: Faixa
    caminho: str = ""
    erro: str = ""
    pulada: bool = False


def nome_arquivo(settings: Settings, faixa: Faixa) -> str:
    nome = settings.track_format.format(
        track_number=f"{faixa.numero:02d}" if faixa.numero else "00",
        title=faixa.titulo,
        artist=faixa.artista,
        album=faixa.album,
    )
    return "".join(c if c not in '/\\:*?"<>|' else "／" for c in nome).strip()


def pasta_album(settings: Settings, faixa: Faixa) -> str:
    pasta = settings.folder_format.format(
        album_artist=faixa.artista,
        album=faixa.album,
        year=faixa.ano or "",
        quality_tag="FLAC",
    ).strip()
    pasta = "".join(c if c not in '/\\:*?"<>|' else "／" for c in pasta)
    return os.path.join(settings.directory, pasta)


def verificar_espaco(settings: Settings) -> str:
    """Pré-verificação best-effort: OSError vira aviso, nunca derruba o lote."""
    if not settings.check_storage:
        return ""
    alvo = settings.directory
    while alvo and not os.path.exists(alvo):
        alvo = os.path.dirname(alvo)
    try:
        livre = shutil.disk_usage(alvo or ".").free
    except OSError as exc:
        return f"não foi possível verificar espaço livre: {exc}"
    return f"{livre / 1e9:.1f} GB livres".replace(".", ",")


async def baixar_lote(
    settings: Settings,
    faixas: list[Faixa],
    baixar_um,  # Callable[[Faixa, str], Awaitable[str]] injetável (teste/catálogo)
    *,
    dry_run: bool = False,
) -> list[ResultadoItem]:
    async def worker(_indice: int, faixa: Faixa) -> ResultadoItem:
        destino = os.path.join(pasta_album(settings, faixa), nome_arquivo(settings, faixa) + ".flac")
        if dry_run:
            return ResultadoItem(faixa=faixa, caminho=destino, pulada=True)
        if os.path.isfile(destino):
            return ResultadoItem(faixa=faixa, caminho=destino, pulada=True)
        try:
            os.makedirs(os.path.dirname(destino), exist_ok=True)
            caminho = await baixar_um(faixa, destino)
        except Exception as exc:  # falha do item, lote segue
            return ResultadoItem(faixa=faixa, erro=str(exc))
        return ResultadoItem(faixa=faixa, caminho=caminho)

    resultados = await run_pool(faixas, worker, workers=max(1, settings.max_workers))
    saida: list[ResultadoItem] = []
    for item in resultados:
        if isinstance(item, Exception):
            raise DownloadError(str(item)) from item
        saida.append(item)
    return saida


def baixar_lote_sync(settings: Settings, faixas: list[Faixa], baixar_um, *, dry_run: bool = False):
    return asyncio.run(baixar_lote(settings, faixas, baixar_um, dry_run=dry_run))
