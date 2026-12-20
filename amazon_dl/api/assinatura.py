"""Assinatura ADP das requisições da API mobile, em Python puro.

A API mobile assinada (desenho da referência amzdl/OrpheusDL) exige,
em cada POST, os cabeçalhos ``x-adp-token``, ``x-adp-alg``
(``SHA256withRSA:1.0``) e ``x-adp-signature``: RSA PKCS#1 v1.5 com
SHA-256 sobre ``<método>\\n<caminho>\\n<data ISO Z>\\n<corpo>\\n<adp>``,
assinado com a chave privada do aparelho registrada no login OAuth
(``mac_dms.device_private_key``).

Sem dependência compilada (a-Shell): a chave é lida de PEM PKCS#1,
PEM PKCS#8 ou DER/base64 cru -- os formatos que o registro devolve --
com um leitor DER mínimo, e a assinatura é ``pow`` modular. Nenhum
segredo é ecoado em erro.
"""

from __future__ import annotations

import base64
import hashlib
from datetime import datetime, timezone

from amazon_dl.nucleo.exceptions import AuthError

# DigestInfo do SHA-256 (prefixo DER antes do hash, RFC 8017).
_PREFIXO_SHA256 = bytes.fromhex("3031300d060960864801650304020105000420")


def _ler_comprimento(dados: bytes, pos: int) -> tuple[int, int]:
    if pos >= len(dados):
        raise AuthError("chave do aparelho ilegível; rode `amdl login` de novo")
    primeiro = dados[pos]
    pos += 1
    if primeiro < 0x80:
        return primeiro, pos
    n = primeiro & 0x7F
    if n == 0 or n > 4 or pos + n > len(dados):
        raise AuthError("chave do aparelho ilegível; rode `amdl login` de novo")
    return int.from_bytes(dados[pos : pos + n], "big"), pos + n


def _ler_tlv(dados: bytes, pos: int) -> tuple[int, bytes, int]:
    """Um TLV DER -> (tag, conteúdo, próxima posição)."""
    if pos >= len(dados):
        raise AuthError("chave do aparelho ilegível; rode `amdl login` de novo")
    tag = dados[pos]
    comprimento, inicio = _ler_comprimento(dados, pos + 1)
    fim = inicio + comprimento
    if fim > len(dados):
        raise AuthError("chave do aparelho ilegível; rode `amdl login` de novo")
    return tag, dados[inicio:fim], fim


def _inteiros_der(conteudo: bytes) -> list[int]:
    inteiros: list[int] = []
    pos = 0
    while pos < len(conteudo):
        tag, valor, pos = _ler_tlv(conteudo, pos)
        if tag == 0x02:  # INTEGER
            inteiros.append(int.from_bytes(valor, "big"))
    return inteiros


def _der_da_chave(texto: str) -> bytes:
    limpo = (texto or "").strip()
    if "-----BEGIN" in limpo:
        corpo = "".join(
            linha.strip()
            for linha in limpo.splitlines()
            if linha.strip() and not linha.strip().startswith("-----")
        )
    else:
        corpo = "".join(limpo.split())
    try:
        return base64.b64decode(corpo, validate=True)
    except (ValueError, TypeError) as exc:
        raise AuthError("chave do aparelho ilegível; rode `amdl login` de novo") from exc


def ler_chave_privada(texto: str) -> tuple[int, int]:
    """PEM/DER da chave do aparelho -> (módulo n, expoente privado d)."""
    der = _der_da_chave(texto)
    tag, conteudo, _ = _ler_tlv(der, 0)
    if tag != 0x30:  # SEQUENCE
        raise AuthError("chave do aparelho ilegível; rode `amdl login` de novo")
    inteiros = _inteiros_der(conteudo)
    if len(inteiros) >= 3 and inteiros[0] == 0:
        # PKCS#1: versão, n, e, d, ...
        if len(inteiros) < 4:
            raise AuthError("chave do aparelho ilegível; rode `amdl login` de novo")
        return inteiros[1], inteiros[3]
    # PKCS#8: versão, algoritmo (SEQUENCE), OCTET STRING com o PKCS#1.
    pos = 0
    while pos < len(conteudo):
        tag_item, valor, pos = _ler_tlv(conteudo, pos)
        if tag_item == 0x04:  # OCTET STRING
            tag_interna, interna, _ = _ler_tlv(valor, 0)
            if tag_interna == 0x30:
                internos = _inteiros_der(interna)
                if len(internos) >= 4 and internos[0] == 0:
                    return internos[1], internos[3]
    raise AuthError("chave do aparelho ilegível; rode `amdl login` de novo")


def assinar_rsa_sha256(mensagem: bytes, n: int, d: int) -> bytes:
    """RSA PKCS#1 v1.5 com SHA-256, só com a biblioteca padrão."""
    digest = _PREFIXO_SHA256 + hashlib.sha256(mensagem).digest()
    tamanho = (n.bit_length() + 7) // 8
    if tamanho < len(digest) + 11:
        raise AuthError("chave do aparelho curta demais; rode `amdl login` de novo")
    preenchimento = b"\xff" * (tamanho - len(digest) - 3)
    bloco = b"\x00\x01" + preenchimento + b"\x00" + digest
    return pow(int.from_bytes(bloco, "big"), d, n).to_bytes(tamanho, "big")


def cabecalhos_adp(
    metodo: str,
    caminho: str,
    corpo: bytes,
    *,
    adp_token: str,
    chave_privada: str,
    agora: datetime | None = None,
) -> dict[str, str]:
    """Cabeçalhos x-adp-* de uma requisição assinada."""
    if not adp_token or not chave_privada:
        raise AuthError(
            "sessão sem credencial de aparelho (ADP): rode `amdl login` "
            "pelo OAuth para registrar o aparelho"
        )
    instante = agora or datetime.now(timezone.utc)
    data = instante.replace(tzinfo=None).isoformat() + "Z"
    mensagem = (
        f"{metodo}\n{caminho}\n{data}\n".encode()
        + corpo
        + f"\n{adp_token}".encode()
    )
    n, d = ler_chave_privada(chave_privada)
    assinatura = base64.b64encode(assinar_rsa_sha256(mensagem, n, d)).decode("ascii")
    return {
        "x-adp-token": adp_token,
        "x-adp-alg": "SHA256withRSA:1.0",
        "x-adp-signature": f"{assinatura}:{data}",
    }
