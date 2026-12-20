"""Parse genérico de manifesto DASH (MPD), sem fato inventado da Amazon.

Lê o XML padrão DASH: representações, codec, largura de banda e
template de segmentos. O que o manifesto real do Amazon entrega
(codec exato, PSSH, taxa) é pendente de validação na conta real.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass


@dataclass
class Representacao:
    id: str = ""
    codec: str = ""
    bandwidth: int | None = None
    sample_rate: int | None = None


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def parse_mpd(xml_texto: str) -> list[Representacao]:
    raiz = ET.fromstring(xml_texto)
    saida: list[Representacao] = []
    for elemento in raiz.iter():
        if _local(elemento.tag) != "Representation":
            continue
        attrs = elemento.attrib
        saida.append(
            Representacao(
                id=attrs.get("id", ""),
                codec=attrs.get("codecs", ""),
                bandwidth=int(attrs["bandwidth"]) if attrs.get("bandwidth", "").isdigit() else None,
                sample_rate=int(attrs["audioSamplingRate"])
                if attrs.get("audioSamplingRate", "").isdigit()
                else None,
            )
        )
    return saida


def tem_pssh(xml_texto: str) -> bool:
    """True se o manifesto anuncia proteção de conteúdo (ex.: Widevine)."""
    return "ContentProtection" in xml_texto
