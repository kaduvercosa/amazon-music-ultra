"""Regiões da conta Amazon Music para a API mobile assinada.

Tabela da referência pública (amzdl/OrpheusDL): domínio da conta ->
continente da API (NA/EU/FE, entra no caminho
``music.amazon.<domínio>/<continente>/api/...``), país/território,
marketplace e locale. Só as regiões que o login oferece; país fora
da tabela não é inventado.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Regiao:
    dominio: str  # com.br, com, co.uk...
    continente: str  # NA | EU | FE
    pais: str  # BR, US, GB...
    marketplace_id: str
    locale: str


_REGIOES: dict[str, Regiao] = {
    "com.br": Regiao("com.br", "NA", "BR", "A2Q3Y263D00KWC", "pt_BR"),
    "com": Regiao("com", "NA", "US", "ATVPDKIKX0DER", "en_US"),
    "ca": Regiao("ca", "NA", "CA", "A2EUQ1WTGCTBG2", "en_CA"),
    "com.mx": Regiao("com.mx", "NA", "MX", "A1AM78C64UM0Y8", "es_MX"),
    "co.uk": Regiao("co.uk", "EU", "GB", "A1F83G8C2ARO7P", "en_GB"),
    "de": Regiao("de", "EU", "DE", "A1PA6795UKMFR9", "de_DE"),
    "fr": Regiao("fr", "EU", "FR", "A13V1IB3VIYZZH", "fr_FR"),
    "es": Regiao("es", "EU", "ES", "A1RKKUPIHCS9HS", "es_ES"),
    "it": Regiao("it", "EU", "IT", "APJ6JRA9NG5V4", "it_IT"),
    "in": Regiao("in", "EU", "IN", "A21TJRUUN4KGV", "hi_IN"),
    "co.jp": Regiao("co.jp", "FE", "JP", "A1VC38T7YXB528", "ja_JP"),
    "com.au": Regiao("com.au", "FE", "AU", "A39IBJ37TRP1C6", "en_AU"),
}

REGIAO_PADRAO = "com.br"


def regiao(dominio: str = "") -> Regiao:
    """Domínio da conta -> Regiao; desconhecido cai no padrão do login."""
    return _REGIOES.get((dominio or "").strip().lower(), _REGIOES[REGIAO_PADRAO])
