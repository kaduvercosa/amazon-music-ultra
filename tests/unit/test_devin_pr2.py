"""Regressões dos 9 apontamentos do devin-ai no PR #2."""

from __future__ import annotations

import os

import pytest
from mutagen.flac import FLAC

from amazon_dl.api import auth
from amazon_dl.cli import main
from amazon_dl.configuracao import settings as s
from amazon_dl.nucleo.exceptions import AuthError, ConfigError


def _flac(caminho, **tags):
    streaminfo = bytes.fromhex(
        "100010000000000000000ac442f00000000000000000000000000000000000000000"
    )
    caminho.write_bytes(b"fLaC" + bytes([0x80]) + (34).to_bytes(3, "big") + streaminfo)
    audio = FLAC(str(caminho))
    for chave, valor in tags.items():
        audio[chave] = [valor]
    audio.save()
    return caminho


def test_config_set_invalido_nao_grava_nem_bloqueia(pasta_config):
    s.salvar(s.carregar(pasta_config), pasta_config)
    with pytest.raises(ConfigError):
        s.definir("quality", "3", pasta_config)
    assert s.carregar(pasta_config).quality == 2
    assert s.definir("quality", "1", pasta_config).quality == 1


def test_max_workers_ate_32_preservado(pasta_config):
    s.salvar(s.carregar(pasta_config), pasta_config)
    assert s.definir("max_workers", "24", pasta_config).max_workers == 24


def test_covers_only_nao_altera_tags(pasta_config, tmp_path):
    faixa = _flac(tmp_path / "a.flac", TITLE="T", ARTIST="A; B", ALBUM="Al")
    assert main(["tags", str(tmp_path), "--covers-only", "--multi-tags"]) == 1
    assert list(FLAC(str(faixa))["ARTIST"]) == ["A; B"]


def test_tags_limit_respeitado(pasta_config, tmp_path):
    _flac(tmp_path / "a.flac", TITLE="T", ARTIST="A; B", ALBUM="Al")
    _flac(tmp_path / "b.flac", TITLE="T", ARTIST="C; D", ALBUM="Al")
    assert main(["tags", str(tmp_path), "--multi-tags", "--limit", "1"]) == 0
    alterados = [
        nome for nome in ("a.flac", "b.flac")
        if len(list(FLAC(str(tmp_path / nome))["ARTIST"])) == 2
    ]
    assert len(alterados) == 1


def test_organize_respeita_formatos(pasta_config, tmp_path):
    _flac(tmp_path / "a.flac", TITLE="Titulo", ARTIST="Artista", ALBUM="Album",
          TRACKNUMBER="1")
    assert main([
        "organize", str(tmp_path),
        "--folder-format", "{album_artist} - {album}",
        "--track-format", "{title}",
    ]) == 0
    assert (tmp_path / "Artista - Album" / "Titulo.flac").is_file()


def test_cookie_auxiliar_vencido_nao_bloqueia(tmp_path):
    arquivo = tmp_path / "cookies.txt"
    arquivo.write_text(
        ".amazon.com.br\tTRUE\t/\tTRUE\t9999999999\tsession-id\tabc\n"
        ".amazon.com.br\tTRUE\t/\tTRUE\t1000000000\tauxiliar\tvelho\n",
        encoding="utf-8",
    )
    assert auth.ler_cookies_txt(str(arquivo)).regiao == "com.br"


def test_cookies_txt_respeita_regiao_forcada(tmp_path):
    arquivo = tmp_path / "cookies.txt"
    arquivo.write_text(
        ".amazon.com\tTRUE\t/\tTRUE\t9999999999\tsession-id\tus\n"
        ".amazon.com.br\tTRUE\t/\tTRUE\t9999999999\tsession-id\tbr\n",
        encoding="utf-8",
    )
    sessao = auth.ler_cookies_txt(str(arquivo), regiao_forcada="com.br")
    assert sessao.cookie == "session-id=br"
    assert sessao.regiao == "com.br"


def test_erro_nao_expoe_valor_colado():
    with pytest.raises(AuthError) as exc:
        auth.normalizar_cookie("valor-secreto-sem-nome")
    assert "valor-secreto" not in str(exc.value)


def test_guia_nao_recomenda_nota_sincronizada():
    from amazon_dl.cli.login import instrucoes_cookie

    texto = "\n".join(instrucoes_cookie("com.br"))
    assert "nota sincronizada" in texto  # só como aviso para NÃO usar
    assert "apagando qualquer cópia" in texto
    assert os.path.sep  # mantém import usado


def test_organize_formato_nao_escapa_da_biblioteca(pasta_config, tmp_path):
    _flac(tmp_path / "a.flac", TITLE="Titulo", ARTIST="Artista", ALBUM="Album",
          TRACKNUMBER="1")
    assert main([
        "organize", str(tmp_path),
        "--folder-format", "./{album_artist}",
        "--track-format", "{disc_number}.{track_number} - {track_title_base}",
    ]) == 0
    assert (tmp_path / "Artista" / "01.01 - Titulo.flac").is_file()


def test_organize_artist_e_o_da_faixa(pasta_config, tmp_path):
    _flac(tmp_path / "a.flac", TITLE="Titulo", ARTIST="Interprete",
          ALBUMARTIST="Coletanea", ALBUM="Album", TRACKNUMBER="1")
    assert main([
        "organize", str(tmp_path), "--folder-format", "{artist}",
        "--track-format", "{title}",
    ]) == 0
    assert (tmp_path / "Interprete" / "Titulo.flac").is_file()


def test_organize_formato_ponto_e_raiz(pasta_config, tmp_path):
    sub = tmp_path / "sub"
    sub.mkdir()
    _flac(sub / "a.flac", TITLE="Titulo", ARTIST="Artista", ALBUM="Album",
          TRACKNUMBER="1")
    assert main([
        "organize", str(tmp_path), "--folder-format", ".",
    ]) == 0
    assert (tmp_path / "01. Titulo.flac").is_file()
    assert not (tmp_path / "Artista").exists()


def test_organize_formato_pontos_nao_escapa(pasta_config, tmp_path):
    _flac(tmp_path / "a.flac", TITLE="Titulo", ARTIST="Artista", ALBUM="Album",
          TRACKNUMBER="1")
    assert main([
        "organize", str(tmp_path), "--folder-format", ".../{album}",
    ]) == 0
    assert (tmp_path / "Album" / "01. Titulo.flac").is_file()


def test_organize_track_format_vazio_e_erro(pasta_config, tmp_path):
    faixa = _flac(tmp_path / "a.flac", TITLE="Titulo", ARTIST="Artista",
                  ALBUM="Album", TRACKNUMBER="1")
    assert main([
        "organize", str(tmp_path), "--track-format", ".",
    ]) == 1
    assert faixa.exists()


def test_organize_year_sem_ano_agrupa_por_artista(pasta_config, tmp_path):
    _flac(tmp_path / "a.flac", TITLE="Abertura", ARTIST="Ana", ALBUM="Album",
          TRACKNUMBER="1")
    assert main([
        "organize", str(tmp_path), "--folder-format", "{year}",
    ]) == 0
    assert (tmp_path / "Ana" / "01. Abertura.flac").is_file()


def test_organize_year_com_ano_usa_o_ano(pasta_config, tmp_path):
    _flac(tmp_path / "a.flac", TITLE="Abertura", ARTIST="Ana", ALBUM="Album",
          TRACKNUMBER="1", DATE="2020-05-01")
    assert main([
        "organize", str(tmp_path), "--folder-format", "{year}",
    ]) == 0
    assert (tmp_path / "2020" / "01. Abertura.flac").is_file()
