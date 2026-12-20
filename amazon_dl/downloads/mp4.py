"""Leitura de caixas MP4 (ISOBMFF) fragmentado, Python puro.

Base comum da descriptografia CENC e do remux: iterar caixas,
achar caixa/caminho e ler ``tfhd``/``trun`` (tamanhos e durações das
amostras de cada fragmento). Desenho da referência amzdl, código
próprio e com limites conferidos: caixa truncada encerra a iteração
em vez de ler fora do arquivo.
"""

from __future__ import annotations

import struct
from collections.abc import Iterator

# Cabeçalho da entrada de amostra de áudio antes das caixas filhas.
CABECALHO_ENTRADA_AUDIO = 36

_TFHD_BASE_DATA_OFFSET = 0x000001
_TFHD_SAMPLE_DESC_INDEX = 0x000002
_TFHD_DEFAULT_DURATION = 0x000008
_TFHD_DEFAULT_SIZE = 0x000010

_TRUN_DATA_OFFSET = 0x000001
_TRUN_FIRST_SAMPLE_FLAGS = 0x000004
_TRUN_SAMPLE_DURATION = 0x000100
_TRUN_SAMPLE_SIZE = 0x000200
_TRUN_SAMPLE_FLAGS = 0x000400
_TRUN_SAMPLE_CTO = 0x000800

Caixa = tuple[bytes, int, int, int]  # tipo, início, conteúdo, fim


def iterar_caixas(buf: bytes | bytearray, inicio: int, fim: int) -> Iterator[Caixa]:
    pos = inicio
    while pos + 8 <= fim:
        tamanho = struct.unpack(">I", buf[pos : pos + 4])[0]
        tipo = bytes(buf[pos + 4 : pos + 8])
        cabecalho = 8
        if tamanho == 1:
            if pos + 16 > fim:
                break
            tamanho = struct.unpack(">Q", buf[pos + 8 : pos + 16])[0]
            cabecalho = 16
        elif tamanho == 0:
            tamanho = fim - pos
        if tamanho < cabecalho or pos + tamanho > fim:
            break
        yield tipo, pos, pos + cabecalho, pos + tamanho
        pos += tamanho


def achar_caixa(
    buf: bytes | bytearray, inicio: int, fim: int, alvo: bytes
) -> Caixa | None:
    for caixa in iterar_caixas(buf, inicio, fim):
        if caixa[0] == alvo:
            return caixa
    return None


def achar_caminho(
    buf: bytes | bytearray, inicio: int, fim: int, *caminho: bytes
) -> Caixa | None:
    atual: Caixa = (b"", inicio, inicio, fim)
    for alvo in caminho:
        achada = achar_caixa(buf, atual[2], atual[3], alvo)
        if achada is None:
            return None
        atual = achada
    return atual


def _flags(buf: bytes | bytearray, conteudo: int) -> int:
    return struct.unpack(">I", b"\x00" + bytes(buf[conteudo + 1 : conteudo + 4]))[0]


def ler_tfhd(
    buf: bytes | bytearray, conteudo: int
) -> tuple[int | None, int, int]:
    """tfhd -> (base_data_offset, duração padrão, tamanho padrão)."""
    flags = _flags(buf, conteudo)
    base: int | None = None
    duracao_padrao = 0
    tamanho_padrao = 0
    pos = conteudo + 8
    if flags & _TFHD_BASE_DATA_OFFSET:
        base = struct.unpack(">Q", buf[pos : pos + 8])[0]
        pos += 8
    if flags & _TFHD_SAMPLE_DESC_INDEX:
        pos += 4
    if flags & _TFHD_DEFAULT_DURATION:
        duracao_padrao = struct.unpack(">I", buf[pos : pos + 4])[0]
        pos += 4
    if flags & _TFHD_DEFAULT_SIZE:
        tamanho_padrao = struct.unpack(">I", buf[pos : pos + 4])[0]
    return base, duracao_padrao, tamanho_padrao


def ler_trun(
    buf: bytes | bytearray,
    conteudo: int,
    duracao_padrao: int,
    tamanho_padrao: int,
) -> tuple[list[tuple[int, int]], int | None]:
    """trun -> ([(tamanho, duração)], data_offset)."""
    flags = _flags(buf, conteudo)
    quantidade = struct.unpack(">I", buf[conteudo + 4 : conteudo + 8])[0]
    pos = conteudo + 8
    data_offset: int | None = None
    if flags & _TRUN_DATA_OFFSET:
        data_offset = struct.unpack(">i", buf[pos : pos + 4])[0]
        pos += 4
    if flags & _TRUN_FIRST_SAMPLE_FLAGS:
        pos += 4
    amostras: list[tuple[int, int]] = []
    for _ in range(quantidade):
        duracao = duracao_padrao
        tamanho = tamanho_padrao
        if flags & _TRUN_SAMPLE_DURATION:
            duracao = struct.unpack(">I", buf[pos : pos + 4])[0]
            pos += 4
        if flags & _TRUN_SAMPLE_SIZE:
            tamanho = struct.unpack(">I", buf[pos : pos + 4])[0]
            pos += 4
        if flags & _TRUN_SAMPLE_FLAGS:
            pos += 4
        if flags & _TRUN_SAMPLE_CTO:
            pos += 4
        amostras.append((tamanho, duracao))
    return amostras, data_offset


def iterar_amostras(buf: bytes | bytearray) -> Iterator[tuple[int, int, int]]:
    """Amostras de todos os fragmentos: (posição, tamanho, duração)."""
    fim = len(buf)
    moof_pendente: Caixa | None = None
    for tipo, inicio, conteudo, caixa_fim in iterar_caixas(buf, 0, fim):
        if tipo == b"moof":
            moof_pendente = (tipo, inicio, conteudo, caixa_fim)
        elif tipo == b"mdat" and moof_pendente is not None:
            yield from _amostras_do_moof(buf, moof_pendente)
            moof_pendente = None


def _amostras_do_moof(
    buf: bytes | bytearray, moof: Caixa
) -> Iterator[tuple[int, int, int]]:
    for tipo, _inicio, conteudo, fim in iterar_caixas(buf, moof[2], moof[3]):
        if tipo != b"traf":
            continue
        tfhd = achar_caixa(buf, conteudo, fim, b"tfhd")
        if tfhd is None:
            continue
        base, duracao_padrao, tamanho_padrao = ler_tfhd(buf, tfhd[2])
        if base is None:
            base = moof[1]
        for tipo_filho, _i, conteudo_filho, _f in iterar_caixas(buf, conteudo, fim):
            if tipo_filho != b"trun":
                continue
            amostras, data_offset = ler_trun(
                buf, conteudo_filho, duracao_padrao, tamanho_padrao
            )
            pos = base + (data_offset or 0)
            for tamanho, duracao in amostras:
                yield pos, tamanho, duracao
                pos += tamanho


def caixa_do_codec(
    buf: bytes | bytearray, moov: Caixa, tipo_alvo: bytes
) -> Caixa | None:
    """Caixa de configuração do codec (dfLa/dOps/...) dentro do stsd."""
    stsd = achar_caminho(buf, moov[2], moov[3], b"trak", b"mdia", b"minf", b"stbl", b"stsd")
    if stsd is None:
        return None
    for _tipo, inicio, _conteudo, fim in iterar_caixas(buf, stsd[2] + 8, stsd[3]):
        filhos = inicio + CABECALHO_ENTRADA_AUDIO
        if filhos >= fim:
            continue
        achada = achar_caixa(buf, filhos, fim, tipo_alvo)
        if achada is not None:
            return achada
    return None
