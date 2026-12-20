"""Parse de URL/ASIN do Amazon Music.

Formatos públicos de URL (music.amazon.<domínio>/albums/<ASIN>,
/tracks/<ASIN>, /playlists/<ASIN>, /artists/<ASIN>, com ``?trackAsin=``
opcional) são o contrato de entrada; ASIN é o identificador de 10
caracteres alfanuméricos usado pela Amazon. Nenhum endpoint interno é
assumido aqui.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urlparse

_ASIN_RE = re.compile(r"^[A-Z0-9]{10}$")
_UUID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)
_TIPOS = {"albums": "album", "tracks": "track", "playlists": "playlist", "artists": "artist"}


@dataclass(frozen=True)
class Referencia:
    tipo: str  # album | track | playlist | artist
    asin: str
    track_asin: str = ""


def eh_asin(valor: str) -> bool:
    return bool(_ASIN_RE.match((valor or "").strip().upper()))


def parse_referencia(entrada: str) -> Referencia:
    """URL ou ASIN pelado -> Referencia; erro claro no resto."""
    texto = (entrada or "").strip()
    if eh_asin(texto):
        # ASIN pelado não diz o tipo; o chamador resolve no catálogo.
        return Referencia(tipo="desconhecido", asin=texto.upper())
    url = urlparse(texto if "://" in texto else f"https://{texto}")
    host = (url.hostname or "").lower()
    if not (host.startswith("music.amazon.") or host.startswith("amazon.")):
        raise ValueError(f"não é uma URL do Amazon Music: {entrada!r}")
    partes = [p for p in url.path.split("/") if p]
    for i, parte in enumerate(partes[:-1]):
        if parte == "playlists" and _UUID_RE.match(partes[i + 1]):
            return Referencia(tipo="playlist", asin=partes[i + 1].lower())
        if parte in _TIPOS and eh_asin(partes[i + 1]):
            track = parse_qs(url.query).get("trackAsin", [""])[0].upper()
            return Referencia(
                tipo=_TIPOS[parte],
                asin=partes[i + 1].upper(),
                track_asin=track if eh_asin(track) else "",
            )
    raise ValueError(f"ASIN não encontrado na URL: {entrada!r}")
