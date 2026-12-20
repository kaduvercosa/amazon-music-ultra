"""Modelos do catálogo Amazon, no vocabulário comum da família ultra.

Só campos que o programa usa e que qualquer fonte de catálogo precisa
entregar; campo ausente fica ``None``/vazio e nunca é inventado nem
apaga valor existente em tag (regra da família).
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Faixa:
    asin: str
    titulo: str
    artista: str = ""
    album: str = ""
    album_asin: str = ""
    numero: int | None = None
    total_faixas: int | None = None
    disco: int | None = None
    total_discos: int | None = None
    duracao_segundos: float | None = None
    ano: int | None = None
    isrc: str = ""
    explicita: bool | None = None
    capa_url: str = ""


@dataclass
class Album:
    asin: str
    titulo: str
    artista: str = ""
    ano: int | None = None
    faixas: list[Faixa] = field(default_factory=list)
    capa_url: str = ""


@dataclass
class Playlist:
    asin: str
    titulo: str
    faixas: list[Faixa] = field(default_factory=list)
    capa_url: str = ""


@dataclass
class Stream:
    """Manifesto resolvido de uma faixa (antes da descriptografia)."""

    asin: str
    manifesto_url: str = ""
    codec: str = ""
    bit_depth: int | None = None
    sample_rate: int | None = None
    protegido: bool = True  # Widevine, até prova em contrário na conta real
