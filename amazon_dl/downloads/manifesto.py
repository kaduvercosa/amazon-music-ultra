"""Parse do manifesto DASH (MPD) do Amazon Music e seleção de qualidade.

Desenho da referência (amzdl/OrpheusDL): cada ``AdaptationSet`` traz
o tier oficial em ``SupplementalProperty schemeIdUri="amz-music:trackType"``
(LD/SD/HD/UHD, ou 3D para espacial -- UHD também aparece no ``ql`` da
BaseURL), a profundidade de bits em ``amz-music:bitDepth`` e a
proteção Widevine em ``ContentProtection`` (PSSH web é o bloco sem
``value``; o de entitlement tem ``value="AmzMusic-2019"``). Cada
``Representation`` traz codec, bandwidth, taxa de amostragem e a
``BaseURL`` do arquivo fragmentado completo.

Qualidade mostrada é a da representação entregue -- tier chamado de
tier, taxa/bits só quando o manifesto os declara (regra da família:
nunca prometer o teto do nível configurado).
"""

from __future__ import annotations

import base64
import binascii
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from urllib.parse import parse_qs, urlsplit

from amazon_dl.nucleo.exceptions import DownloadError

# Nível do config (0/1/2) -> tier do manifesto.
TIER_DO_NIVEL = {0: "SD", 1: "HD", 2: "UHD"}
NOME_DO_TIER = {"LD": "LD", "SD": "SD", "HD": "HD", "UHD": "Ultra HD", "3D": "Espacial"}
_RANK_TIER = {"LD": 0, "SD": 1, "HD": 2, "UHD": 3}
_CODECS_ESPACIAIS = {"ec-3", "eac3", "ac-3", "ac-4", "mha1", "mhm1"}


@dataclass
class Representacao:
    id: str = ""
    codec: str = ""
    bandwidth: int | None = None
    sample_rate: int | None = None
    bit_depth: int | None = None
    tier: str = ""  # LD | SD | HD | UHD | 3D
    base_url: str = ""
    pssh: str = ""  # PSSH Widevine web (base64), do AdaptationSet

    @property
    def espacial(self) -> bool:
        return self.tier == "3D" or self.codec.lower() in _CODECS_ESPACIAIS

    def rotulo_qualidade(self) -> str:
        """Qualidade real desta representação, sem prometer o que não veio."""
        codec = self.codec.upper() if self.codec else "áudio"
        if self.codec.lower() == "flac":
            if self.bit_depth and self.sample_rate:
                taxa = self.sample_rate / 1000
                taxa_txt = f"{taxa:g}"
                return f"FLAC {self.bit_depth}bit/{taxa_txt}kHz"
            return "FLAC"
        if self.codec.lower() == "opus":
            if self.bandwidth:
                return f"Opus {round(self.bandwidth / 1000)}kbps"
            return "Opus"
        if self.espacial:
            nome = "Dolby Atmos" if self.codec.lower() in ("ec-3", "eac3", "ac-3", "ac-4") else "360 Reality Audio"
            return nome
        if self.bandwidth:
            return f"{codec} {round(self.bandwidth / 1000)}kbps"
        return codec

    def etiqueta_pasta(self) -> str:
        """``[FLAC 24/96]`` e afins; vazio quando a real é desconhecida."""
        if self.codec.lower() == "flac" and self.bit_depth and self.sample_rate:
            return f"[FLAC {self.bit_depth}/{round(self.sample_rate / 1000)}]"
        if self.codec.lower() == "opus" and self.bandwidth:
            return f"[Opus {round(self.bandwidth / 1000)}]"
        if self.espacial:
            return "[Atmos]" if self.codec.lower() in ("ec-3", "eac3", "ac-3", "ac-4") else "[360RA]"
        return ""


@dataclass
class Manifesto:
    asin: str = ""
    representacoes: list[Representacao] = field(default_factory=list)

    def pssh(self) -> str:
        for rep in self.representacoes:
            if rep.pssh:
                return rep.pssh
        return ""


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _filhos(elemento: ET.Element, nome: str) -> list[ET.Element]:
    return [filho for filho in elemento if _local(filho.tag) == nome]


def _inteiro(texto: str | None) -> int | None:
    try:
        return int(texto) if texto else None
    except ValueError:
        return None


def _pssh_web(adaptation: ET.Element) -> str:
    for protecao in _filhos(adaptation, "ContentProtection"):
        esquema = protecao.get("schemeIdUri", "")
        if "edef8ba9-79d6-4ace-a3c8-27dcd51d21ed" not in esquema.lower():
            continue
        if protecao.get("value"):
            continue  # entitlement (AmzMusic-2019), não é o PSSH web
        for filho in protecao:
            if _local(filho.tag) == "pssh" and filho.text and filho.text.strip():
                return filho.text.strip()
    return ""


def _tier_do_adaptation(adaptation: ET.Element, base_url: str) -> str:
    for propriedade in _filhos(adaptation, "SupplementalProperty"):
        if propriedade.get("schemeIdUri") == "amz-music:trackType":
            valor = (propriedade.get("value") or "").strip().upper()
            if valor:
                return valor
    # Sem trackType, o ql da BaseURL declara o tier (referência OrpheusDL).
    consulta = parse_qs(urlsplit(base_url).query)
    for chave in ("ql",):
        valores = consulta.get(chave) or []
        if valores:
            return valores[0].strip().upper()
    return ""


def _bit_depth(adaptation: ET.Element, representacao: ET.Element) -> int | None:
    for elemento in (representacao, adaptation):
        for propriedade in _filhos(elemento, "SupplementalProperty"):
            if propriedade.get("schemeIdUri") == "amz-music:bitDepth":
                valor = _inteiro(propriedade.get("value"))
                if valor:
                    return valor
    return None


def parse_mpd(xml_texto: str, asin: str = "") -> Manifesto:
    try:
        raiz = ET.fromstring(xml_texto)
    except ET.ParseError as exc:
        raise DownloadError("manifesto DASH ilegível (XML inválido)") from exc
    manifesto = Manifesto(asin=asin)
    for adaptation in raiz.iter():
        if _local(adaptation.tag) != "AdaptationSet":
            continue
        pssh = _pssh_web(adaptation)
        for elemento in _filhos(adaptation, "Representation"):
            base_url = ""
            for filho in _filhos(elemento, "BaseURL"):
                if filho.text and filho.text.strip():
                    base_url = filho.text.strip()
                    break
            if not base_url:
                continue
            codec_bruto = (elemento.get("codecs") or "").strip()
            # codecs pode vir "flac" ou com parâmetros; fica o nome base.
            codec = re.split(r"[.,;]", codec_bruto)[0].strip().lower()
            manifesto.representacoes.append(
                Representacao(
                    id=elemento.get("id", ""),
                    codec=codec,
                    bandwidth=_inteiro(elemento.get("bandwidth")),
                    sample_rate=_inteiro(elemento.get("audioSamplingRate")),
                    bit_depth=_bit_depth(adaptation, elemento),
                    tier=_tier_do_adaptation(adaptation, base_url),
                    base_url=base_url,
                    pssh=pssh,
                )
            )
    if not manifesto.representacoes:
        raise DownloadError("manifesto DASH sem representação baixável")
    return manifesto


def tem_pssh(xml_texto: str) -> bool:
    """True se o manifesto anuncia proteção de conteúdo (ex.: Widevine)."""
    return "ContentProtection" in xml_texto


def selecionar(
    manifesto: Manifesto, nivel: int, *, permitir_fallback: bool = True
) -> Representacao:
    """Representação linear do nível pedido, com a qualidade real dela.

    Sem fallback, tier exato ou erro por item (nunca entregar menor em
    silêncio). Com fallback, a maior até o teto; se só houver acima do
    teto, a menor acima (entregar o que existe, mostrando a real).
    Espacial (Atmos/360RA) não entra na seleção linear.
    """
    lineares = [r for r in manifesto.representacoes if not r.espacial]
    if not lineares:
        raise DownloadError("manifesto só com áudio espacial; nada linear para baixar")
    tier_pedido = TIER_DO_NIVEL.get(nivel, "UHD")
    rank_pedido = _RANK_TIER[tier_pedido]

    def chave(rep: Representacao) -> tuple[int, int, int, int]:
        return (
            _RANK_TIER.get(rep.tier, -1),
            rep.bit_depth or 0,
            rep.sample_rate or 0,
            rep.bandwidth or 0,
        )

    exatas = [r for r in lineares if r.tier == tier_pedido]
    if exatas:
        return max(exatas, key=chave)
    if not permitir_fallback:
        disponiveis = ", ".join(sorted({r.tier or "?" for r in lineares}))
        raise DownloadError(
            f"qualidade {NOME_DO_TIER.get(tier_pedido, tier_pedido)} indisponível "
            f"nesta faixa (manifesto: {disponiveis}) e fallback desligado"
        )
    ate_o_teto = [r for r in lineares if _RANK_TIER.get(r.tier, 99) <= rank_pedido]
    if ate_o_teto:
        return max(ate_o_teto, key=chave)
    return min(lineares, key=chave)


def pssh_bytes(pssh_base64: str) -> bytes:
    try:
        return base64.b64decode(pssh_base64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise DownloadError("PSSH do manifesto ilegível (base64 inválido)") from exc
