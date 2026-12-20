"""Escrita de tags FLAC do amazon-music-ultra.

Regra da família: nunca apagar valor existente com vazio; só substituir
com valor novo. Multi-tags só quando ligado na config.
"""

from __future__ import annotations

from mutagen.flac import FLAC

from amazon_dl.api.models import Faixa


def montar_tags(faixa: Faixa, *, multi: bool = False) -> dict[str, list[str]]:
    tags: dict[str, list[str]] = {}

    def por(chave: str, valor: object) -> None:
        if valor is None or valor == "":
            return
        texto = str(valor)
        tags[chave] = [p.strip() for p in texto.split(";") if p.strip()] if multi else [texto]

    por("TITLE", faixa.titulo)
    por("ARTIST", faixa.artista)
    por("ALBUMARTIST", faixa.artista)
    por("ALBUM", faixa.album)
    por("DATE", faixa.ano)
    por("ISRC", faixa.isrc)
    por("AMAZON_ASIN", faixa.asin)
    if faixa.numero:
        por("TRACKNUMBER", faixa.numero)
    if faixa.total_faixas:
        por("TRACKTOTAL", faixa.total_faixas)
    if faixa.disco:
        por("DISCNUMBER", faixa.disco)
    if faixa.total_discos:
        por("DISCTOTAL", faixa.total_discos)
    return tags


def gravar(caminho: str, faixa: Faixa, *, multi: bool = False) -> list[str]:
    """Grava só o que mudou; devolve os campos alterados (diff real)."""
    audio = FLAC(caminho)
    mudancas: list[str] = []
    for chave, valores in montar_tags(faixa, multi=multi).items():
        atuais = list(audio.get(chave, []))
        if atuais != valores:
            audio[chave] = valores
            mudancas.append(chave)
    if mudancas:
        audio.save()
    return mudancas
