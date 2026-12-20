import asyncio
import os

import pytest

from amazon_dl.api.models import Faixa
from amazon_dl.configuracao.settings import Settings
from amazon_dl.downloads.downloader import baixar_lote, nome_arquivo
from amazon_dl.downloads.manifesto import parse_mpd, tem_pssh
from amazon_dl.tags.escrita import montar_tags

pytestmark = pytest.mark.unit


def test_nome_e_tags_sem_inventar():
    faixa = Faixa(asin="B077F6QG2S", titulo="A/B", artista="X", numero=3)
    assert nome_arquivo(Settings(), faixa) == "03. A／B"
    tags = montar_tags(faixa)
    assert tags["AMAZON_ASIN"] == ["B077F6QG2S"]
    assert "ISRC" not in tags and "DATE" not in tags


def test_mpd_generico():
    xml = """<MPD><Period><AdaptationSet>
      <Representation id="1" codecs="flac" bandwidth="1000" audioSamplingRate="96000">
        <BaseURL>https://exemplo.invalid/faixa.mp4</BaseURL>
      </Representation>
      <ContentProtection schemeIdUri="urn:uuid:edef8ba9-79d6-4ace-a3c8-27dcd51d21ed"/>
    </AdaptationSet></Period></MPD>"""
    reps = parse_mpd(xml).representacoes
    assert reps[0].codec == "flac" and reps[0].sample_rate == 96000
    assert tem_pssh(xml)


def test_pool_ordem_e_falha_isolada(tmp_path):
    settings = Settings(directory=str(tmp_path))
    faixas = [Faixa(asin=f"B00000000{i}", titulo=f"T{i}", artista="X", album="A") for i in range(5)]

    async def baixar(faixa, destino):
        await asyncio.sleep(0)
        if faixa.titulo == "T2":
            raise RuntimeError("falha do item")
        with open(destino, "wb") as fh:
            fh.write(b"x")
        return destino

    resultados = asyncio.run(baixar_lote(settings, faixas, baixar))
    assert [r.faixa.titulo for r in resultados] == [f"T{i}" for i in range(5)]
    assert resultados[2].erro and all(os.path.isfile(r.caminho) for i, r in enumerate(resultados) if i != 2)


def test_dry_run_nao_grava(tmp_path):
    settings = Settings(directory=str(tmp_path))
    faixas = [Faixa(asin="B000000001", titulo="T", artista="X", album="A")]

    async def baixar(faixa, destino):  # pragma: no cover - não deve rodar
        raise AssertionError("dry-run baixou")

    resultados = asyncio.run(baixar_lote(settings, faixas, baixar, dry_run=True))
    assert resultados[0].pulada and not os.path.exists(resultados[0].caminho)
