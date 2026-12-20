"""Descriptografia CENC (AES-128-CTR) do MP4 fragmentado, em processo.

Desenho da referência amzdl: o esquema sai do ``sinf`` da entrada de
amostra protegida (só ``cenc``; ``cbcs`` é recusado com erro claro),
IV/tamanho de IV e IV constante saem do ``tenc``, e cada amostra é
descriptografada no lugar com os IVs/subamostras do ``senc`` do seu
fragmento. As caixas de proteção viram ``free`` para o arquivo
resultante não se anunciar mais protegido. Sem ffmpeg/shaka: é isto
que faz o download funcionar no a-Shell.
"""

from __future__ import annotations

import struct

from amazon_dl.downloads import mp4
from amazon_dl.downloads.aes import aes_ctr
from amazon_dl.nucleo.exceptions import DownloadError

_PROTECAO = (b"senc", b"saiz", b"saio", b"sinf")


def _esquema_e_tenc(
    buf: bytearray,
) -> tuple[bytes | None, int, bytes | None, bytes | None]:
    """(esquema, tamanho do IV, kid, IV constante) do sinf/tenc."""
    moov = mp4.achar_caixa(buf, 0, len(buf), b"moov")
    if moov is None:
        return None, 0, None, None
    stsd = mp4.achar_caminho(
        buf, moov[2], moov[3], b"trak", b"mdia", b"minf", b"stbl", b"stsd"
    )
    if stsd is None:
        return None, 0, None, None
    for _tipo, inicio, _conteudo, fim in mp4.iterar_caixas(buf, stsd[2] + 8, stsd[3]):
        filhos = inicio + mp4.CABECALHO_ENTRADA_AUDIO
        if filhos >= fim:
            continue
        sinf = mp4.achar_caixa(buf, filhos, fim, b"sinf")
        if sinf is None:
            continue
        esquema: bytes | None = None
        schm = mp4.achar_caixa(buf, sinf[2], sinf[3], b"schm")
        if schm is not None and schm[2] + 8 <= schm[3]:
            esquema = bytes(buf[schm[2] + 4 : schm[2] + 8])
        schi = mp4.achar_caixa(buf, sinf[2], sinf[3], b"schi")
        if schi is None:
            return esquema, 0, None, None
        tenc = mp4.achar_caixa(buf, schi[2], schi[3], b"tenc")
        if tenc is None or tenc[2] + 24 > tenc[3]:
            return esquema, 0, None, None
        tamanho_iv = buf[tenc[2] + 7]
        kid = bytes(buf[tenc[2] + 8 : tenc[2] + 24])
        iv_constante: bytes | None = None
        if tamanho_iv == 0 and tenc[2] + 25 <= tenc[3]:
            tamanho_constante = buf[tenc[2] + 24]
            iv_constante = bytes(
                buf[tenc[2] + 25 : tenc[2] + 25 + tamanho_constante]
            )
        return esquema, tamanho_iv, kid, iv_constante
    return None, 0, None, None


def kid_do_arquivo(dados: bytes) -> bytes | None:
    """KID declarado no tenc (para casar com a chave da licença)."""
    return _esquema_e_tenc(bytearray(dados))[2]


def _ler_senc(
    buf: bytearray, conteudo: int, tamanho_iv: int
) -> list[tuple[bytes, list[tuple[int, int]]]]:
    flags = struct.unpack(">I", b"\x00" + bytes(buf[conteudo + 1 : conteudo + 4]))[0]
    quantidade = struct.unpack(">I", buf[conteudo + 4 : conteudo + 8])[0]
    pos = conteudo + 8
    entradas: list[tuple[bytes, list[tuple[int, int]]]] = []
    for _ in range(quantidade):
        iv = bytes(buf[pos : pos + tamanho_iv])
        pos += tamanho_iv
        subamostras: list[tuple[int, int]] = []
        if flags & 0x000002:
            total = struct.unpack(">H", buf[pos : pos + 2])[0]
            pos += 2
            for _sub in range(total):
                claro, cifrado = struct.unpack(">HI", buf[pos : pos + 6])
                subamostras.append((claro, cifrado))
                pos += 6
        entradas.append((iv, subamostras))
    return entradas


def _descriptografar_amostra(
    buf: bytearray,
    pos: int,
    tamanho: int,
    chave: bytes,
    iv: bytes,
    subamostras: list[tuple[int, int]],
) -> None:
    iv16 = iv.ljust(16, b"\x00")[:16]
    if not subamostras:
        buf[pos : pos + tamanho] = aes_ctr(bytes(buf[pos : pos + tamanho]), chave, iv16)
        return
    # Subamostras: trechos claros ficam; o contador avança só sobre o
    # cifrado, em blocos de 16 com o resíduo carregado entre trechos.
    contador = int.from_bytes(iv16, "big")
    deslocamento = 0
    fluxo = b""
    for claro, cifrado in subamostras:
        deslocamento += claro
        restante = cifrado
        while restante > 0:
            if not fluxo:
                fluxo = aes_ctr(b"\x00" * 16, chave, contador.to_bytes(16, "big"))
                contador = (contador + 1) % (1 << 128)
            usar = min(restante, len(fluxo))
            inicio = pos + deslocamento
            buf[inicio : inicio + usar] = bytes(
                b ^ f for b, f in zip(buf[inicio : inicio + usar], fluxo, strict=False)
            )
            fluxo = fluxo[usar:]
            deslocamento += usar
            restante -= usar


def descriptografar(dados: bytes, chave: bytes) -> bytes:
    """fMP4 protegido -> fMP4 limpo, pronto para o remux."""
    if len(chave) != 16:
        raise DownloadError("chave de conteúdo Widevine com tamanho inválido")
    buf = bytearray(dados)
    esquema, tamanho_iv, _kid, iv_constante = _esquema_e_tenc(buf)
    if esquema is not None and esquema != b"cenc":
        raise DownloadError(
            f"esquema de proteção {esquema.decode('ascii', 'replace')} não "
            "suportado (só cenc/AES-CTR)"
        )
    moof_pendente: mp4.Caixa | None = None
    for tipo, inicio, conteudo, fim in list(mp4.iterar_caixas(buf, 0, len(buf))):
        if tipo == b"moof":
            moof_pendente = (tipo, inicio, conteudo, fim)
        elif tipo == b"mdat" and moof_pendente is not None:
            _descriptografar_moof(buf, moof_pendente, chave, tamanho_iv, iv_constante)
            moof_pendente = None
    # Caixas de proteção viram free (mesmo tamanho, sem deslocar nada).
    for tipo, inicio, _conteudo, _fim in list(mp4.iterar_caixas(buf, 0, len(buf))):
        if tipo == b"moov":
            _limpar_protecao(buf, inicio, _fim)
        elif tipo == b"moof":
            _limpar_protecao(buf, inicio, _fim)
    return bytes(buf)


def _descriptografar_moof(
    buf: bytearray,
    moof: mp4.Caixa,
    chave: bytes,
    tamanho_iv: int,
    iv_constante: bytes | None,
) -> None:
    for tipo, _inicio, conteudo, fim in mp4.iterar_caixas(buf, moof[2], moof[3]):
        if tipo != b"traf":
            continue
        tfhd = mp4.achar_caixa(buf, conteudo, fim, b"tfhd")
        if tfhd is None:
            continue
        base, duracao_padrao, tamanho_padrao = mp4.ler_tfhd(buf, tfhd[2])
        if base is None:
            base = moof[1]
        senc = mp4.achar_caixa(buf, conteudo, fim, b"senc")
        entradas = _ler_senc(buf, senc[2], tamanho_iv) if senc else []
        indice = 0
        for tipo_filho, _i, conteudo_filho, _f in mp4.iterar_caixas(buf, conteudo, fim):
            if tipo_filho != b"trun":
                continue
            amostras, data_offset = mp4.ler_trun(
                buf, conteudo_filho, duracao_padrao, tamanho_padrao
            )
            pos = base + (data_offset or 0)
            for tamanho, _duracao in amostras:
                if indice < len(entradas):
                    iv, subamostras = entradas[indice]
                elif iv_constante is not None:
                    iv, subamostras = iv_constante, []
                else:
                    iv, subamostras = b"", []
                if iv or iv_constante is not None:
                    _descriptografar_amostra(
                        buf, pos, tamanho, chave, iv or iv_constante or b"", subamostras
                    )
                pos += tamanho
                indice += 1


def _limpar_protecao(buf: bytearray, inicio: int, fim: int) -> None:
    for tipo, caixa_inicio, conteudo, caixa_fim in mp4.iterar_caixas(buf, inicio, fim):
        if tipo in _PROTECAO:
            buf[caixa_inicio + 4 : caixa_inicio + 8] = b"free"
        elif tipo in (b"sbgp", b"sgpd"):
            # Grupo seig referencia a proteção; sem ela, vira free também.
            if b"seig" in bytes(buf[conteudo:caixa_fim]):
                buf[caixa_inicio + 4 : caixa_inicio + 8] = b"free"
        elif tipo == b"stsd":
            # Entradas de amostra: filhas só depois do cabeçalho de áudio.
            for _t, entrada_inicio, _c, entrada_fim in mp4.iterar_caixas(
                buf, conteudo + 8, caixa_fim
            ):
                filhos = entrada_inicio + mp4.CABECALHO_ENTRADA_AUDIO
                if filhos < entrada_fim:
                    _limpar_protecao(buf, filhos, entrada_fim)
        elif tipo in (b"moov", b"trak", b"mdia", b"minf", b"stbl", b"moof", b"traf"):
            _limpar_protecao(buf, conteudo, caixa_fim)
