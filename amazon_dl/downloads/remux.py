"""Remux do fMP4 limpo para o arquivo final, sem ffmpeg.

Desenho da referência amzdl, código próprio:

- FLAC: blocos de metadados do ``dfLa`` (pulando os 4 bytes iniciais
  de versão/flags) + amostras como frames FLAC, com a flag de último
  bloco corrigida. STREAMINFO primeiro, como o formato exige.
- Opus: ``OpusHead`` reconstruído do ``dOps`` e amostras reframadas
  em páginas Ogg (lacing, CRC Ogg e granule a 48 kHz).
- Espacial MP4 (Atmos/360RA): achata o fragmentado reconstruindo
  ``stts``/``stsc``/``stsz``/``stco`` e removendo ``mvex``/``pssh``.
- AC-4: sync frame ``0xAC40`` + tamanho por amostra.

A extensão sai do codec real da representação, nunca do tier.
"""

from __future__ import annotations

import struct

from amazon_dl.downloads import mp4
from amazon_dl.nucleo.exceptions import DownloadError

_EXTENSOES = {
    "flac": ".flac",
    "opus": ".opus",
    "ec-3": ".mp4",
    "eac3": ".mp4",
    "ac-3": ".mp4",
    "ac-4": ".ac4",
    "mha1": ".mp4",
    "mhm1": ".mp4",
    "mp4a": ".m4a",
}


def extensao(codec: str) -> str:
    return _EXTENSOES.get((codec or "").strip().lower(), ".m4a")


def remux(dados: bytes, codec: str) -> bytes:
    """fMP4 limpo + codec da representação -> bytes do arquivo final."""
    normalizado = (codec or "").strip().lower()
    if normalizado == "flac":
        return _remux_flac(dados)
    if normalizado == "opus":
        return _remux_opus(dados)
    if normalizado == "ac-4":
        return _remux_ac4(dados)
    return _achatar_mp4(dados)


def _amostras(dados: bytes) -> list[bytes]:
    return [
        dados[pos : pos + tamanho]
        for pos, tamanho, _duracao in mp4.iterar_amostras(dados)
        if tamanho > 0 and pos + tamanho <= len(dados)
    ]


def _remux_flac(dados: bytes) -> bytes:
    moov = mp4.achar_caixa(dados, 0, len(dados), b"moov")
    if moov is None:
        raise DownloadError("manifesto sem moov; stream FLAC ilegível")
    dfla = mp4.caixa_do_codec(dados, moov, b"dfLa")
    if dfla is None:
        raise DownloadError("stream FLAC sem dfLa; não dá para remontar")
    conteudo = dados[dfla[2] + 4 : dfla[3]]  # pula versão/flags do dfLa
    blocos: list[tuple[int, bytes]] = []
    pos = 0
    while pos + 4 <= len(conteudo):
        tipo = conteudo[pos] & 0x7F
        tamanho = int.from_bytes(conteudo[pos + 1 : pos + 4], "big")
        blocos.append((tipo, conteudo[pos + 4 : pos + 4 + tamanho]))
        pos += 4 + tamanho
    if not blocos or blocos[0][0] != 0:
        raise DownloadError("dfLa sem STREAMINFO; não dá para remontar o FLAC")
    saida = bytearray(b"fLaC")
    for indice, (tipo, bloco) in enumerate(blocos):
        ultimo = 0x80 if indice == len(blocos) - 1 else 0x00
        saida.append(ultimo | tipo)
        saida += len(bloco).to_bytes(3, "big")
        saida += bloco
    for amostra in _amostras(dados):
        saida += amostra
    return bytes(saida)


# CRC do Ogg (polinômio 0x04C11DB7, sem reflexão) -- tabela gerada.
def _gerar_tabela_crc() -> tuple[int, ...]:
    tabela = []
    for valor in range(256):
        crc = valor << 24
        for _ in range(8):
            crc = ((crc << 1) ^ 0x04C11DB7) & 0xFFFFFFFF if crc & 0x80000000 else (crc << 1) & 0xFFFFFFFF
        tabela.append(crc)
    return tuple(tabela)


_TABELA_CRC = _gerar_tabela_crc()


def _crc_ogg(dados: bytes) -> int:
    crc = 0
    for byte in dados:
        crc = ((crc << 8) & 0xFFFFFFFF) ^ _TABELA_CRC[((crc >> 24) ^ byte) & 0xFF]
    return crc


def _pagina_ogg(
    serial: int, sequencia: int, granule: int, tipo: int, segmentos: list[bytes]
) -> bytes:
    tabela = bytearray()
    corpo = bytearray()
    for segmento in segmentos:
        corpo += segmento
        restante = len(segmento)
        while restante >= 255:
            tabela.append(255)
            restante -= 255
        tabela.append(restante)
    cabecalho = bytearray(b"OggS")
    cabecalho.append(0)  # versão
    cabecalho.append(tipo)
    cabecalho += struct.pack("<q", granule)
    cabecalho += struct.pack("<I", serial)
    cabecalho += struct.pack("<I", sequencia)
    cabecalho += b"\x00\x00\x00\x00"  # CRC, preenchido abaixo
    cabecalho.append(len(tabela))
    cabecalho += tabela
    pagina = bytes(cabecalho) + bytes(corpo)
    crc = _crc_ogg(pagina)
    return pagina[:22] + struct.pack("<I", crc) + pagina[26:]


def _remux_opus(dados: bytes) -> bytes:
    moov = mp4.achar_caixa(dados, 0, len(dados), b"moov")
    if moov is None:
        raise DownloadError("manifesto sem moov; stream Opus ilegível")
    dops = mp4.caixa_do_codec(dados, moov, b"dOps")
    if dops is None or dops[3] - dops[2] < 11:
        raise DownloadError("stream Opus sem dOps; não dá para remontar")
    bruto = dados[dops[2] : dops[3]]
    # dOps: versão, canais, pre-skip (BE), taxa de entrada (BE), ganho (BE), família.
    canais = bruto[1]
    pre_skip = struct.unpack(">H", bruto[2:4])[0]
    taxa_entrada = struct.unpack(">I", bruto[4:8])[0]
    ganho = struct.unpack(">h", bruto[8:10])[0]
    familia = bruto[10]
    cabecalho = bytearray(b"OpusHead")
    cabecalho.append(1)
    cabecalho.append(canais)
    cabecalho += struct.pack("<H", pre_skip)
    cabecalho += struct.pack("<I", taxa_entrada)
    cabecalho += struct.pack("<h", ganho)
    cabecalho.append(familia)
    if familia != 0 and len(bruto) > 11:
        cabecalho += bruto[11:]
    serial = 0x414D5A4C  # "AMZL"
    saida = bytearray(_pagina_ogg(serial, 0, 0, 0x02, [bytes(cabecalho)]))
    tags = b"OpusTags" + struct.pack("<I", 0) + struct.pack("<I", 0)
    saida += _pagina_ogg(serial, 1, 0, 0x00, [tags])
    sequencia = 2
    granule = 0
    amostras = [
        (pos, tamanho, duracao)
        for pos, tamanho, duracao in mp4.iterar_amostras(dados)
        if tamanho > 0 and pos + tamanho <= len(dados)
    ]
    if not amostras:
        raise DownloadError("stream Opus sem amostras")
    for indice, (pos, tamanho, duracao) in enumerate(amostras):
        granule += duracao
        tipo = 0x04 if indice == len(amostras) - 1 else 0x00
        saida += _pagina_ogg(
            serial, sequencia, granule, tipo, [dados[pos : pos + tamanho]]
        )
        sequencia += 1
    return bytes(saida)


def _remux_ac4(dados: bytes) -> bytes:
    saida = bytearray()
    for amostra in _amostras(dados):
        saida += b"\xac\x40" + struct.pack(">H", len(amostra)) + amostra
    if not saida:
        raise DownloadError("stream AC-4 sem amostras")
    return bytes(saida)


def _caixa(tipo: bytes, conteudo: bytes) -> bytes:
    return struct.pack(">I", len(conteudo) + 8) + tipo + conteudo


def _achatar_mp4(dados: bytes) -> bytes:
    """fMP4 -> MP4 comum (espacial/AAC), tabelas reconstruídas."""
    moov = mp4.achar_caixa(dados, 0, len(dados), b"moov")
    if moov is None:
        raise DownloadError("stream sem moov; não dá para remontar")
    amostras = [
        (pos, tamanho, duracao)
        for pos, tamanho, duracao in mp4.iterar_amostras(dados)
        if tamanho > 0 and pos + tamanho <= len(dados)
    ]
    if not amostras:
        raise DownloadError("stream sem amostras")
    corpo_mdat = b"".join(dados[pos : pos + tamanho] for pos, tamanho, _d in amostras)

    def reconstruir(inicio: int, fim: int) -> bytes:
        saida = bytearray()
        for tipo, caixa_inicio, conteudo, caixa_fim in mp4.iterar_caixas(
            dados, inicio, fim
        ):
            if tipo in (b"mvex", b"pssh", b"senc", b"saiz", b"saio", b"sinf"):
                continue
            if tipo == b"stts":
                entradas: list[tuple[int, int]] = []
                for _p, _t, duracao in amostras:
                    if entradas and entradas[-1][1] == duracao:
                        entradas[-1] = (entradas[-1][0] + 1, duracao)
                    else:
                        entradas.append((1, duracao))
                conteudo_novo = b"\x00\x00\x00\x00" + struct.pack(">I", len(entradas))
                for quantidade, duracao in entradas:
                    conteudo_novo += struct.pack(">II", quantidade, duracao)
                saida += _caixa(b"stts", conteudo_novo)
            elif tipo == b"stsc":
                saida += _caixa(
                    b"stsc",
                    b"\x00\x00\x00\x00" + struct.pack(">IIII", 1, 1, len(amostras), 1),
                )
            elif tipo == b"stsz":
                conteudo_novo = b"\x00\x00\x00\x00" + struct.pack(
                    ">II", 0, len(amostras)
                )
                for _p, tamanho, _d in amostras:
                    conteudo_novo += struct.pack(">I", tamanho)
                saida += _caixa(b"stsz", conteudo_novo)
            elif tipo in (b"stco", b"co64"):
                # Deslocamento preenchido depois (depende do tamanho do moov).
                saida += _caixa(b"stco", b"\x00\x00\x00\x00" + struct.pack(">II", 1, 0))
            elif tipo == b"stsd":
                saida += _caixa(b"stsd", _stsd_limpo(dados, conteudo, caixa_fim))
            elif tipo in (b"moov", b"trak", b"mdia", b"minf", b"stbl"):
                saida += _caixa(tipo, reconstruir(conteudo, caixa_fim))
            elif tipo == b"mvhd" or tipo == b"tkhd" or tipo == b"mdhd":
                saida += _duracao_corrigida(tipo, dados[caixa_inicio:caixa_fim], amostras)
            else:
                saida += dados[caixa_inicio:caixa_fim]
        return bytes(saida)

    moov_novo = _caixa(b"moov", reconstruir(moov[2], moov[3]))
    ftyp = mp4.achar_caixa(dados, 0, len(dados), b"ftyp")
    cabecalho = dados[ftyp[1] : ftyp[3]] if ftyp else _caixa(b"ftyp", b"isom\x00\x00\x02\x00isomiso2")
    deslocamento_mdat = len(cabecalho) + len(moov_novo) + 8
    # Preenche o stco reconstruído (único chunk, logo após o moov).
    marcador = b"\x00\x00\x00\x00" + struct.pack(">II", 1, 0)
    posicao = moov_novo.find(b"stco" + marcador)
    if posicao >= 0:
        alvo = posicao + 4 + len(marcador) - 4
        moov_novo = (
            moov_novo[:alvo]
            + struct.pack(">I", deslocamento_mdat)
            + moov_novo[alvo + 4 :]
        )
    return cabecalho + moov_novo + _caixa(b"mdat", corpo_mdat)


def _stsd_limpo(dados: bytes, conteudo: int, fim: int) -> bytes:
    """stsd sem proteção: entrada enca vira o codec do frma, sinf sai."""
    saida = bytearray(dados[conteudo : conteudo + 8])  # versão/flags + contagem
    for tipo, inicio, _c, entrada_fim in mp4.iterar_caixas(dados, conteudo + 8, fim):
        filhos = inicio + mp4.CABECALHO_ENTRADA_AUDIO
        if filhos >= entrada_fim:
            saida += dados[inicio:entrada_fim]
            continue
        tipo_real = tipo
        corpo = bytearray(dados[inicio + 8 : filhos])
        for filho_tipo, filho_inicio, filho_conteudo, filho_fim in mp4.iterar_caixas(
            dados, filhos, entrada_fim
        ):
            if filho_tipo in (b"sinf", b"free"):
                # A descriptografia renomeia sinf -> free, mas o frma
                # (codec original) continua dentro dele.
                frma = mp4.achar_caixa(dados, filho_conteudo, filho_fim, b"frma")
                if frma is not None and frma[3] - frma[2] >= 4:
                    tipo_real = bytes(dados[frma[2] : frma[2] + 4])
                continue
            corpo += dados[filho_inicio:filho_fim]
        saida += _caixa(tipo_real, bytes(corpo))
    return bytes(saida)


def _duracao_corrigida(
    tipo: bytes, caixa_bruta: bytes, amostras: list[tuple[int, int, int]]
) -> bytes:
    """mvhd/tkhd/mdhd com a duração total real das amostras."""
    total = sum(duracao for _p, _t, duracao in amostras)
    buf = bytearray(caixa_bruta)
    versao = buf[8]
    if tipo == b"mvhd":
        pos = 8 + (28 if versao == 1 else 16)
        escala_pos = 8 + (24 if versao == 1 else 12)
    elif tipo == b"tkhd":
        pos = 8 + (28 if versao == 1 else 20)
        escala_pos = -1
    else:  # mdhd
        pos = 8 + (28 if versao == 1 else 16)
        escala_pos = 8 + (24 if versao == 1 else 12)
    if escala_pos >= 0 and escala_pos + 4 <= len(buf):
        # A duração já está na escala da caixa quando ela é a do mdia;
        # mvhd usa a própria escala: sem converter, só mdhd recebe o
        # total; mvhd/tkhd mantêm o valor se a escala diferir.
        if tipo == b"mdhd":
            if versao == 1 and pos + 8 <= len(buf):
                buf[pos : pos + 8] = struct.pack(">Q", total)
            elif versao == 0 and pos + 4 <= len(buf):
                buf[pos : pos + 4] = struct.pack(">I", total)
    return bytes(buf)
