"""Modelos do catálogo Amazon, no vocabulário comum da família ultra.

Só campos que o programa usa e que a API mobile de metadados entrega
(referência amzdl/OrpheusDL); campo ausente fica ``None``/vazio e
nunca é inventado nem apaga valor existente em tag (regra da família).
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Faixa:
    asin: str
    titulo: str
    artista: str = ""
    artista_asin: str = ""
    album: str = ""
    album_asin: str = ""
    artista_album: str = ""
    numero: int | None = None
    total_faixas: int | None = None
    disco: int | None = None
    total_discos: int | None = None
    duracao_segundos: float | None = None
    ano: int | None = None
    data: str = ""  # AAAA-MM-DD quando a API entrega a data cheia
    isrc: str = ""
    explicita: bool | None = None
    capa_url: str = ""
    compositores: list[str] = field(default_factory=list)
    genero: str = ""
    gravadora: str = ""
    copyright: str = ""


@dataclass
class Album:
    asin: str
    titulo: str
    artista: str = ""
    artista_asin: str = ""
    ano: int | None = None
    data: str = ""
    faixas: list[Faixa] = field(default_factory=list)
    capa_url: str = ""
    genero: str = ""
    gravadora: str = ""
    copyright: str = ""
    total_faixas: int | None = None


@dataclass
class Playlist:
    asin: str
    titulo: str
    faixas: list[Faixa] = field(default_factory=list)
    capa_url: str = ""
    curador: str = ""


@dataclass
class ResultadoBusca:
    asin: str
    tipo: str  # track | album | artist | playlist
    titulo: str
    artista: str = ""


@dataclass
class Stream:
    """Manifesto resolvido de uma faixa (antes da descriptografia)."""

    asin: str
    manifesto_url: str = ""
    codec: str = ""
    bit_depth: int | None = None
    sample_rate: int | None = None
    protegido: bool = True  # Widevine, até prova em contrário na conta real
