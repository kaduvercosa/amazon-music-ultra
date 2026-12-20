"""Download igual ao amzdl, offline: assinatura, manifesto, CENC, remux.

Nenhuma rede, nenhum segredo real: chave RSA falsa gerada no teste,
fMP4 sintético cifrado com chave falsa e transporte falso do cliente.
"""

from __future__ import annotations

import base64
import json
import os
import struct
import sys
import types

import pytest

from amazon_dl.api import auth
from amazon_dl.api.assinatura import assinar_rsa_sha256, cabecalhos_adp, ler_chave_privada
from amazon_dl.api.cliente import ClienteAmazon
from amazon_dl.api.models import Album, Faixa
from amazon_dl.configuracao.settings import Settings
from amazon_dl.downloads import cenc, downloader, remux, widevine
from amazon_dl.downloads.aes import aes_ctr, aes_ctr_puro
from amazon_dl.downloads.manifesto import parse_mpd, selecionar
from amazon_dl.letras.amazon import parse_letra
from amazon_dl.nucleo.exceptions import AuthError, DownloadError, WidevineIndisponivelError

pytestmark = pytest.mark.unit

CHAVE = bytes(range(16))
KID = bytes(range(16, 32))
IV = bytes(range(8))


def _caixa(tipo: bytes, conteudo: bytes) -> bytes:
    return struct.pack(">I", len(conteudo) + 8) + tipo + conteudo


def _streaminfo() -> bytes:
    # STREAMINFO de 34 bytes: 24bit/96kHz, 2 canais (campos empacotados).
    dados = bytearray(34)
    dados[0:2] = struct.pack(">H", 4096)
    dados[2:4] = struct.pack(">H", 4096)
    taxa, canais_menos1, bits_menos1 = 96000, 1, 23
    empacotado = (taxa << 44) | (canais_menos1 << 41) | (bits_menos1 << 36)
    dados[10:18] = empacotado.to_bytes(8, "big")
    return bytes(dados)


def _fmp4(
    codec: bytes,
    amostras_claras: list[bytes],
    *,
    iv: bytes = IV,
    subamostras: bool = False,
    esquema: bytes = b"cenc",
) -> bytes:
    """fMP4 protegido sintético (enca + sinf/tenc + moof/senc/trun + mdat)."""
    if codec == b"flac":
        config = _caixa(
            b"dfLa",
            b"\x00\x00\x00\x00"
            + bytes([0x80]) + (34).to_bytes(3, "big") + _streaminfo(),
        )
    elif codec == b"opus":
        dops = bytes([0, 2]) + struct.pack(">H", 312) + struct.pack(">I", 48000)
        dops += struct.pack(">h", 0) + bytes([0])
        config = _caixa(b"dOps", dops)
    else:
        config = _caixa(b"dec3", b"\x00" * 8)
    tenc = _caixa(
        b"tenc",
        b"\x00\x00\x00\x00\x00\x00\x01" + bytes([len(iv)]) + KID,
    )
    sinf = _caixa(
        b"sinf",
        _caixa(b"frma", codec)
        + _caixa(b"schm", b"\x00\x00\x00\x00" + esquema + struct.pack(">I", 0x10000))
        + _caixa(b"schi", tenc),
    )
    cabecalho_entrada = b"\x00" * 6 + struct.pack(">H", 1) + b"\x00" * 8
    cabecalho_entrada += struct.pack(">HHHHI", 2, 16, 0, 0, 48000 << 16)
    entrada = _caixa(b"enca", cabecalho_entrada + sinf + config)
    stsd = _caixa(b"stsd", b"\x00\x00\x00\x00" + struct.pack(">I", 1) + entrada)
    stbl = _caixa(
        b"stbl",
        stsd
        + _caixa(b"stts", b"\x00\x00\x00\x00" + struct.pack(">I", 0))
        + _caixa(b"stsc", b"\x00\x00\x00\x00" + struct.pack(">I", 0))
        + _caixa(b"stsz", b"\x00\x00\x00\x00" + struct.pack(">II", 0, 0))
        + _caixa(b"stco", b"\x00\x00\x00\x00" + struct.pack(">I", 0)),
    )
    mdhd = _caixa(
        b"mdhd",
        b"\x00\x00\x00\x00" + struct.pack(">IIII", 0, 0, 48000, 0) + b"\x55\xc4\x00\x00",
    )
    moov = _caixa(
        b"moov",
        _caixa(b"mvex", _caixa(b"trex", b"\x00" * 24))
        + _caixa(
            b"trak",
            _caixa(b"mdia", mdhd + _caixa(b"minf", stbl)),
        ),
    )
    ftyp = _caixa(b"ftyp", b"isom\x00\x00\x02\x00isomiso6dash")

    cifradas: list[bytes] = []
    entradas_senc = b""
    for amostra in amostras_claras:
        iv16 = iv.ljust(16, b"\x00")
        if subamostras:
            claro, resto = amostra[:4], amostra[4:]
            cifradas.append(claro + aes_ctr(resto, CHAVE, iv16))
            entradas_senc += iv + struct.pack(">HHI", 1, 4, len(resto))
        else:
            cifradas.append(aes_ctr(amostra, CHAVE, iv16))
            entradas_senc += iv
    flags_senc = 0x000002 if subamostras else 0
    senc = _caixa(
        b"senc",
        b"\x00" + flags_senc.to_bytes(3, "big")
        + struct.pack(">I", len(amostras_claras)) + entradas_senc,
    )
    # tfhd com base_data_offset; trun com data-offset + duração + tamanho.
    inicio_moof = len(ftyp) + len(moov)
    tfhd = _caixa(
        b"tfhd",
        b"\x00\x00\x00\x01" + struct.pack(">I", 1) + struct.pack(">Q", inicio_moof),
    )

    def montar_trun(data_offset: int) -> bytes:
        corpo = b"\x00\x00\x03\x01" + struct.pack(">I", len(amostras_claras))
        corpo += struct.pack(">i", data_offset)
        for amostra in amostras_claras:
            corpo += struct.pack(">II", 48000, len(amostra))
        return _caixa(b"trun", corpo)

    traf_provisorio = _caixa(b"traf", tfhd + senc + montar_trun(0))
    moof_provisorio = _caixa(b"moof", traf_provisorio)
    trun = montar_trun(len(moof_provisorio) + 8)  # + cabeçalho do mdat
    moof = _caixa(b"moof", _caixa(b"traf", tfhd + senc + trun))
    mdat = _caixa(b"mdat", b"".join(cifradas))
    return ftyp + moov + moof + mdat


def _chave_rsa_falsa(formato: str = "pkcs1") -> tuple[str, object]:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    chave = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    if formato == "pkcs1":
        pem = chave.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.TraditionalOpenSSL,
            serialization.NoEncryption(),
        )
    else:
        pem = chave.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    return pem.decode("ascii"), chave


# -- assinatura ADP ------------------------------------------------------


@pytest.mark.parametrize("formato", ["pkcs1", "pkcs8"])
def test_assinatura_rsa_pura_confere(formato):
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding

    pem, chave = _chave_rsa_falsa(formato)
    n, d = ler_chave_privada(pem)
    mensagem = b"POST\n/NA/api/muse/\n2026-12-20T00:00:00Z\n{}\ntoken-falso"
    assinatura = assinar_rsa_sha256(mensagem, n, d)
    chave.public_key().verify(  # não levanta se confere
        assinatura, mensagem, padding.PKCS1v15(), hashes.SHA256()
    )
    cabecalhos = cabecalhos_adp(
        "POST", "/NA/api/muse/", b"{}", adp_token="token-falso", chave_privada=pem
    )
    assert cabecalhos["x-adp-alg"] == "SHA256withRSA:1.0"
    assert cabecalhos["x-adp-signature"].endswith("Z")
    with pytest.raises(AuthError):
        cabecalhos_adp("POST", "/x", b"{}", adp_token="", chave_privada=pem)
    with pytest.raises(AuthError):
        ler_chave_privada("não é chave")


# -- AES / CENC / remux ----------------------------------------------------


def test_aes_puro_vetor_e_contra_cryptography():
    # FIPS-197 / vetor conhecido do AES-128 com chave e bloco zerados.
    assert aes_ctr_puro(b"\x00" * 16, bytes(16), bytes(16)).hex() == (
        "66e94bd4ef8a2c3b884cfa59ca342b2e"
    )
    dados = bytes(range(256)) * 3
    assert aes_ctr_puro(dados, CHAVE, IV.ljust(16, b"\x00")) == aes_ctr(
        dados, CHAVE, IV.ljust(16, b"\x00")
    )


def test_cenc_flac_ponta_a_ponta():
    frames = [b"\xff\xf8" + bytes([i]) * 100 for i in range(3)]
    protegido = _fmp4(b"flac", frames)
    assert cenc.kid_do_arquivo(protegido) == KID
    limpo = cenc.descriptografar(protegido, CHAVE)
    assert b"senc" not in limpo and b"sinf" not in limpo
    flac = remux.remux(limpo, "flac")
    assert flac.startswith(b"fLaC")
    assert flac.endswith(b"".join(frames))
    import io

    from mutagen.flac import FLAC

    info = FLAC(io.BytesIO(flac)).info
    assert info.bits_per_sample == 24 and info.sample_rate == 96000


def test_cenc_subamostras_e_esquema_recusado():
    frames = [bytes(range(64))]
    limpo = cenc.descriptografar(_fmp4(b"flac", frames, subamostras=True), CHAVE)
    assert remux.remux(limpo, "flac").endswith(frames[0])
    with pytest.raises(DownloadError, match="cbcs"):
        cenc.descriptografar(_fmp4(b"flac", frames, esquema=b"cbcs"), CHAVE)


def test_remux_opus_e_tags(tmp_path):
    amostras = [b"\xfc" + bytes([i]) * 50 for i in range(2)]
    limpo = cenc.descriptografar(_fmp4(b"opus", amostras), CHAVE)
    opus = remux.remux(limpo, "opus")
    assert opus.startswith(b"OggS") and b"OpusHead" in opus
    caminho = tmp_path / "faixa.opus"
    caminho.write_bytes(opus)
    from mutagen.oggopus import OggOpus

    from amazon_dl.tags.escrita import gravar

    faixa = Faixa(asin="B000000001", titulo="T", artista="A", album="Al", numero=1)
    gravar(str(caminho), faixa, qualidade_real="Opus 256kbps", capa=b"\xff\xd8\xff\xe0capa")
    audio = OggOpus(str(caminho))
    assert audio["TITLE"] == ["T"] and audio["COMMENT"] == ["Opus 256kbps"]
    assert "METADATA_BLOCK_PICTURE" in audio


def test_remux_mp4_espacial_e_ac4():
    amostras = [bytes([7]) * 40, bytes([8]) * 30]
    limpo = cenc.descriptografar(_fmp4(b"ec-3", amostras), CHAVE)
    mp4 = remux.remux(limpo, "ec-3")
    assert b"mvex" not in mp4 and b"enca" not in mp4 and b"ec-3" in mp4
    assert mp4.endswith(b"".join(amostras))
    ac4 = remux.remux(limpo, "ac-4")
    assert ac4.startswith(b"\xac\x40" + struct.pack(">H", 40))


# -- manifesto ---------------------------------------------------------------


def _mpd() -> str:
    pssh_web = base64.b64encode(b"pssh-web-falso").decode()
    return f"""<MPD xmlns="urn:mpeg:dash:schema:mpd:2011"
      xmlns:cenc="urn:mpeg:cenc:2013"><Period>
      <AdaptationSet mimeType="audio">
        <SupplementalProperty schemeIdUri="amz-music:trackType" value="UHD"/>
        <ContentProtection schemeIdUri="urn:uuid:edef8ba9-79d6-4ace-a3c8-27dcd51d21ed"
          value="AmzMusic-2019"><cenc:pssh>ZW50aXRsZW1lbnQ=</cenc:pssh></ContentProtection>
        <ContentProtection schemeIdUri="urn:uuid:edef8ba9-79d6-4ace-a3c8-27dcd51d21ed">
          <cenc:pssh>{pssh_web}</cenc:pssh></ContentProtection>
        <Representation id="uhd" codecs="flac" bandwidth="3000000" audioSamplingRate="96000">
          <SupplementalProperty schemeIdUri="amz-music:bitDepth" value="24"/>
          <BaseURL>https://exemplo.invalid/uhd.mp4</BaseURL>
        </Representation>
      </AdaptationSet>
      <AdaptationSet mimeType="audio">
        <SupplementalProperty schemeIdUri="amz-music:trackType" value="SD"/>
        <Representation id="sd" codecs="opus" bandwidth="256000" audioSamplingRate="48000">
          <BaseURL>https://exemplo.invalid/sd.mp4</BaseURL>
        </Representation>
      </AdaptationSet>
      <AdaptationSet mimeType="audio">
        <SupplementalProperty schemeIdUri="amz-music:trackType" value="3D"/>
        <Representation id="atmos" codecs="ec-3" bandwidth="768000" audioSamplingRate="48000">
          <BaseURL>https://exemplo.invalid/atmos.mp4</BaseURL>
        </Representation>
      </AdaptationSet>
    </Period></MPD>"""


def test_manifesto_parse_e_selecao_real():
    manifesto = parse_mpd(_mpd(), asin="B000000001")
    assert manifesto.pssh() == base64.b64encode(b"pssh-web-falso").decode()
    uhd = selecionar(manifesto, 2)
    assert uhd.codec == "flac" and uhd.rotulo_qualidade() == "FLAC 24bit/96kHz"
    assert uhd.etiqueta_pasta() == "[FLAC 24/96]"
    assert selecionar(manifesto, 0).rotulo_qualidade() == "Opus 256kbps"
    # HD não existe: fallback entrega a maior até o teto (SD), mostrando a real.
    assert selecionar(manifesto, 1).tier == "SD"
    with pytest.raises(DownloadError, match="fallback desligado"):
        selecionar(manifesto, 1, permitir_fallback=False)
    with pytest.raises(DownloadError):
        parse_mpd("<MPD></MPD>")


def test_etiqueta_pasta_mista():
    manifesto = parse_mpd(_mpd())
    reps = manifesto.representacoes[:2]
    assert downloader.etiqueta_qualidade(reps) == "FLAC 24/96 + Opus 256"
    assert downloader.etiqueta_qualidade([]) == ""


# -- letra -------------------------------------------------------------------


def test_letra_xray():
    letra = parse_letra({
        "lyricsResponseCode": "1002",
        "lyrics": {"lines": [
            {"startTime": 1000, "text": "primeira"},
            {"startTime": 61500, "text": "segunda"},
        ]},
    })
    assert letra.lrc() == "[00:01.00]primeira\n[01:01.50]segunda"
    assert parse_letra({"lyricsResponseCode": "2001", "lyrics": {}}).linhas == []
    assert parse_letra({"lyrics": {"lines": "formato errado"}}).linhas == []


# -- cliente com transporte falso ---------------------------------------------


def _sessao_falsa(pasta: str = "") -> auth.Sessao:
    pem, _chave = _chave_rsa_falsa()
    return auth.Sessao(
        cookie="session-id=falso",
        regiao="com.br",
        metodo="oauth",
        access_token="a",
        refresh_token="r",
        device_serial="serial-falso",
        adp_token="adp-falso",
        device_private_key=pem,
    )


def _transporte_falso(registro: list) -> object:
    def enviar(metodo, url, cabecalhos, corpo):
        registro.append((metodo, url, cabecalhos, corpo))
        alvo = cabecalhos.get("x-amz-target", "")
        if alvo.endswith("authorizeDevice"):
            dados = {"device": {"customerId": "cliente-falso"}}
        elif alvo.endswith("MusicEnsembleService.lookup"):
            dados = {
                "albumList": [{
                    "asin": "B0000000AL",
                    "title": "Álbum Teste",
                    "primaryArtistName": "Artista",
                    "image": "https://exemplo.invalid/capa.jpg",
                    "trackCount": 1,
                    "originalReleaseDate": 1700000000000,
                    "productDetails": {
                        "primaryGenreName": "Rock",
                        "label": "Gravadora",
                        "copyright": "© 2023",
                    },
                    "tracks": [{
                        "asin": "B000000001", "title": "Faixa Um",
                        "trackNum": 1, "discNum": 1,
                    }],
                }],
                "trackList": [{
                    "asin": "B000000001",
                    "title": "Faixa Um [Explicit]",
                    "artist": {"name": "Artista", "asin": "B0000000AR"},
                    "album": {"asin": "B0000000AL", "title": "Álbum Teste"},
                    "trackNum": 1, "discNum": 1, "duration": 200,
                    "isrc": "BRXXX2300001",
                    "parentalControls": {"hasExplicitLanguage": True},
                    "songWriters": ["Compositora"],
                }],
            }
        elif alvo.endswith("getDashManifestsV2"):
            dados = {"contentResponseList": [{
                "contentIdentifier": {"identifier": "B000000001", "identifierType": "ASIN"},
                "contentResponseStatusCode": "SUCCESS",
                "manifest": _mpd(),
            }]}
        elif alvo.endswith("getLicenseForPlaybackV2"):
            dados = {"license": base64.b64encode(b"licenca-falsa").decode()}
        elif alvo.endswith("getLyricsByTrackAsinBatch"):
            dados = {"lyricsResponseList": [{
                "lyricsResponseCode": "1002",
                "lyrics": {"lines": [{"startTime": 0, "text": "letra"}]},
            }]}
        elif "TenzingTextSearch" in alvo:
            dados = {"results": [{
                "label": "catalog_album", "totalHitCount": 1,
                "hits": [{"document": {
                    "asin": "B0000000AL", "title": "Álbum Teste",
                    "primaryArtistName": "Artista",
                }}],
            }]}
        elif alvo.endswith("getCatalogPlaylistByAsin"):
            dados = {"playlist": {
                "metadata": {"title": "Minha Playlist", "curatedBy": "Amazon"},
                "tracks": [{"metadata": {
                    "asin": "B000000001", "title": "Faixa Um",
                    "artistName": "Artista", "albumName": "Álbum Teste",
                }}],
            }}
        else:
            return 404, {}, b"{}"
        return 200, {}, json.dumps(dados).encode()

    return enviar


def test_cliente_fluxo_assinado(tmp_path):
    registro: list = []
    sessao = _sessao_falsa()
    auth.salvar_sessao(sessao, str(tmp_path))  # como o login deixa
    cliente = ClienteAmazon(
        sessao, pasta_perfil=str(tmp_path), transporte=_transporte_falso(registro)
    )
    album = cliente.album("B0000000AL")
    assert album.titulo == "Álbum Teste" and album.ano == 2023
    assert album.faixas[0].titulo == "Faixa Um"  # sem o rótulo [Explicit]
    assert album.faixas[0].isrc == "BRXXX2300001"
    assert album.faixas[0].compositores == ["Compositora"]
    assert album.faixas[0].genero == "Rock"

    manifesto = cliente.manifesto("B000000001")
    assert selecionar(manifesto, 2).codec == "flac"
    # customer_id veio do authorizeDevice e ficou persistido na sessão.
    assert sessao.customer_id == "cliente-falso"
    assert auth.carregar_sessao(str(tmp_path)).customer_id == "cliente-falso"

    assert cliente.licenca("B000000001", "ZGVzYWZpbw==")
    assert cliente.buscar("teste", "album")[0].asin == "B0000000AL"
    assert cliente.playlist("B0000000PL").faixas[0].asin == "B000000001"
    assert parse_letra(cliente.letra("B000000001")).texto_puro() == "letra"

    # Toda chamada POST saiu assinada e para a região da conta.
    posts = [r for r in registro if r[0] == "POST"]
    assert posts and all("x-adp-signature" in r[2] for r in posts)
    assert all("music.amazon.com.br/NA/api/" in r[1] or "music-xray" in r[1] for r in posts)


def test_cliente_cookie_nao_assina_e_erro_http():
    sessao = auth.Sessao(cookie="session-id=falso", metodo="cookie", regiao="com.br")
    cliente = ClienteAmazon(sessao, transporte=lambda *a: (200, {}, b"{}"))
    with pytest.raises(AuthError, match="login por cookie não baixa"):
        cliente.album("B0000000AL")

    sessao_oauth = _sessao_falsa()
    cliente403 = ClienteAmazon(
        sessao_oauth,
        transporte=lambda *a: (403, {}, json.dumps({"message": "negado"}).encode()),
    )
    with pytest.raises(AuthError, match="HTTP 403"):
        cliente403.album("B0000000AL")


# -- widevine com pywidevine falso --------------------------------------------


def test_widevine_obter_chave_com_modulo_falso(monkeypatch, tmp_path):
    cdm_arquivo = tmp_path / "aparelho.wvd"
    cdm_arquivo.write_bytes(b"wvd-falso")

    class ChaveFalsa:
        type = "CONTENT"
        kid = types.SimpleNamespace(bytes=KID)
        key = CHAVE

    class CdmFalso:
        @staticmethod
        def from_device(aparelho):
            return CdmFalso()

        def open(self):
            return "sessao"

        def get_license_challenge(self, sessao, pssh):
            assert pssh.dados == b"pssh-falso"
            return b"desafio-falso"

        def parse_license(self, sessao, licenca):
            assert licenca == b"licenca-falsa"

        def get_keys(self, sessao):
            return [ChaveFalsa()]

        def close(self, sessao):
            pass

    modulo_cdm = types.ModuleType("pywidevine.cdm")
    modulo_cdm.Cdm = CdmFalso
    modulo_device = types.ModuleType("pywidevine.device")
    modulo_device.Device = types.SimpleNamespace(load=lambda caminho: object())
    modulo_pssh = types.ModuleType("pywidevine.pssh")
    modulo_pssh.PSSH = lambda dados: types.SimpleNamespace(dados=dados)
    pacote = types.ModuleType("pywidevine")
    monkeypatch.setitem(sys.modules, "pywidevine", pacote)
    monkeypatch.setitem(sys.modules, "pywidevine.cdm", modulo_cdm)
    monkeypatch.setitem(sys.modules, "pywidevine.device", modulo_device)
    monkeypatch.setitem(sys.modules, "pywidevine.pssh", modulo_pssh)
    monkeypatch.setattr(widevine, "extra_instalado", lambda: True)

    def trocar(desafio_base64: str) -> str:
        assert base64.b64decode(desafio_base64) == b"desafio-falso"
        return base64.b64encode(b"licenca-falsa").decode()

    chave = widevine.obter_chave(b"pssh-falso", str(cdm_arquivo), trocar, kid=KID)
    assert chave == CHAVE
    with pytest.raises(WidevineIndisponivelError, match="WIDEVINE.md"):
        widevine.exigir("")
    with pytest.raises(WidevineIndisponivelError, match="não encontrado"):
        widevine.exigir(str(tmp_path / "sumiu.wvd"))


# -- downloader ponta a ponta (cliente falso) ----------------------------------


class _ClienteFalso:
    def __init__(self, protegido: bytes) -> None:
        self.protegido = protegido

    def manifestos(self, asins):
        return {asin: parse_mpd(_mpd(), asin=asin) for asin in asins}

    def baixar_stream(self, url):
        return self.protegido

    def licenca(self, asin, desafio):
        return base64.b64encode(b"licenca-falsa").decode()

    def letra(self, asin):
        return {
            "lyricsResponseCode": "1002",
            "lyrics": {"lines": [{"startTime": 500, "text": "verso"}]},
        }

    def baixar_capa(self, url):
        return b"\xff\xd8\xff\xe0capa-falsa"


def test_download_ponta_a_ponta(tmp_path, monkeypatch):
    import asyncio

    monkeypatch.setattr(
        downloader.widevine, "obter_chave", lambda *a, **k: CHAVE
    )
    frames = [b"\xff\xf8" + b"\x00" * 80]
    cliente = _ClienteFalso(_fmp4(b"flac", frames))
    faixa = Faixa(
        asin="B000000001", titulo="Faixa Um", artista="Artista",
        artista_album="Artista", album="Álbum Teste", numero=1,
        total_faixas=1, disco=1, total_discos=1, ano=2023,
        capa_url="https://exemplo.invalid/capa.jpg",
    )
    settings = Settings(directory=str(tmp_path), quality=2)
    plano = downloader.planejar_album(settings, cliente, [faixa])
    assert plano.pasta.endswith("[FLAC 24／96]")  # barra vira ／ no disco
    resultados = asyncio.run(
        downloader.baixar_plano(
            settings, cliente, plano, capa=b"\xff\xd8\xff\xe0capa-falsa"
        )
    )
    resultado = resultados[0]
    assert not resultado.erro and os.path.isfile(resultado.caminho)
    assert resultado.qualidade_real == "FLAC 24bit/96kHz"
    assert os.path.isfile(os.path.splitext(resultado.caminho)[0] + ".lrc")
    downloader.gravar_capa_e_sentinela(
        settings, plano, resultados, b"\xff\xd8\xff\xe0capa-falsa"
    )
    assert os.path.isfile(os.path.join(plano.pasta, "cover.jpg"))
    assert not os.path.exists(os.path.join(plano.pasta, ".missing.txt"))

    from mutagen.flac import FLAC

    audio = FLAC(resultado.caminho)
    assert audio["TITLE"] == ["Faixa Um"]
    assert audio["COMMENT"] == ["FLAC 24bit/96kHz"]
    assert audio["LYRICS"] == ["verso"]
    assert audio.pictures

    # Segunda rodada: existente pulado, sem regravar.
    resultados2 = asyncio.run(downloader.baixar_plano(settings, cliente, plano))
    assert resultados2[0].pulada and not resultados2[0].erro

    # Falha de um item não derruba o lote e vira sentinela do retry.
    faixa_ruim = Faixa(asin="B000000002", titulo="Ruim", artista="Artista",
                       album="Álbum Teste", numero=2)
    plano_ruim = downloader.planejar_album(settings, cliente, [faixa_ruim])
    plano_ruim.erros["B000000002"] = "manifesto recusado"
    resultados3 = asyncio.run(downloader.baixar_plano(settings, cliente, plano_ruim))
    assert resultados3[0].erro
    downloader.gravar_capa_e_sentinela(settings, plano_ruim, resultados3, None)
    with open(os.path.join(plano_ruim.pasta, ".missing.txt"), encoding="utf-8") as fh:
        assert "B000000002" in fh.read()


def test_cli_dl_e_search_com_cliente_falso(tmp_path, monkeypatch, capsys):
    import amazon_dl.cli as cli
    from amazon_dl.cli import main

    frames = [b"\xff\xf8" + b"\x00" * 40]
    cliente = _ClienteFalso(_fmp4(b"flac", frames))
    album = Album(
        asin="B0000000AL", titulo="Álbum Teste", artista="Artista",
        faixas=[Faixa(
            asin="B000000001", titulo="Faixa Um", artista="Artista",
            artista_album="Artista", album="Álbum Teste", numero=1,
            total_faixas=1, ano=2023,
        )],
    )
    cliente.album = lambda asin: album  # type: ignore[attr-defined]
    cliente.buscar = lambda termo, tipo, limite: [  # type: ignore[attr-defined]
        types.SimpleNamespace(asin="B0000000AL", titulo="Álbum Teste", artista="Artista")
    ]
    monkeypatch.setattr(cli, "_cliente", lambda args, settings: cliente)
    monkeypatch.setattr(cli.auth, "tem_login", lambda pasta=None: True)
    monkeypatch.setattr(cli.widevine, "exigir", lambda cdm="": None)
    monkeypatch.setattr(downloader.widevine, "obter_chave", lambda *a, **k: CHAVE)
    monkeypatch.setenv("HOME", str(tmp_path))

    codigo = main([
        "dl", "https://music.amazon.com.br/albums/B0000000AL",
        "-d", str(tmp_path / "downloads"),
    ])
    saida = capsys.readouterr().out
    assert codigo == 0
    assert "FLAC 24bit/96kHz" in saida and "Álbum Teste" in saida
    assert list((tmp_path / "downloads").rglob("*.flac"))

    assert main(["search", "teste", "-t", "album"]) == 0
    assert "B0000000AL" in capsys.readouterr().out


def test_regressoes_devin_pr7(tmp_path, monkeypatch):
    import asyncio

    # Sentinela mescla: baixar uma não apaga as outras pendências.
    settings = Settings(directory=str(tmp_path))
    faixa = Faixa(asin="B000000001", titulo="Um", artista="A", album="Al", numero=1)
    plano = downloader.PlanoLote(faixas=[faixa], pasta=str(tmp_path / "album"))
    os.makedirs(plano.pasta)
    with open(os.path.join(plano.pasta, ".missing.txt"), "w", encoding="utf-8") as fh:
        fh.write("#contexto:playlist:Minha\nB000000001\nB000000002\n")
    downloader.gravar_capa_e_sentinela(
        settings, plano,
        [downloader.ResultadoItem(faixa=faixa, caminho="x.flac")], None,
    )
    conteudo = open(os.path.join(plano.pasta, ".missing.txt"), encoding="utf-8").read()
    assert "B000000002" in conteudo and "B000000001" not in conteudo
    assert "#contexto:playlist:Minha" in conteudo

    # Retag dry-run não grava.
    from mutagen.flac import FLAC

    from amazon_dl.tags.escrita import gravar

    frames = [b"\xff\xf8" + b"\x00" * 40]
    cliente = _ClienteFalso(_fmp4(b"flac", frames))
    monkeypatch.setattr(downloader.widevine, "obter_chave", lambda *a, **k: CHAVE)
    plano2 = downloader.planejar_album(settings, cliente, [faixa])
    resultado = asyncio.run(downloader.baixar_plano(settings, cliente, plano2))[0]
    faixa2 = Faixa(asin="B000000001", titulo="Outro Título", artista="A", album="Al")
    mudancas = gravar(resultado.caminho, faixa2, dry_run=True)
    assert "TITLE" in mudancas
    assert FLAC(resultado.caminho)["TITLE"] == ["Um"]
