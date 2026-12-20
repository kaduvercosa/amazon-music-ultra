"""Regressões dos 9 apontamentos do devin-ai no PR #1."""

import os
import stat
import subprocess
import sys

import pytest
from mutagen.flac import FLAC

from amazon_dl.api import auth
from amazon_dl.biblioteca.local import duplicatas, listar_audio, stats
from amazon_dl.cli import main
from amazon_dl.configuracao import settings as s

pytestmark = pytest.mark.unit


def _flac(caminho, **tags):
    # FLAC mínimo válido: cabeçalho fLaC + STREAMINFO zerado aceito pelo mutagen.
    caminho.parent.mkdir(parents=True, exist_ok=True)
    streaminfo = bytes.fromhex(
        "100010000000000000000ac442f00000000000000000000000000000000000000000"
    )
    caminho.write_bytes(b"fLaC" + bytes([0x80]) + (34).to_bytes(3, "big") + streaminfo)
    audio = FLAC(str(caminho))
    for chave, valor in tags.items():
        audio[chave] = [valor]
    audio.save()
    return caminho


def test_config_set_respeita_perfil(pasta_config, tmp_path):
    assert main(["--perfil", "estudio", "config", "set", "directory", str(tmp_path / "novas")]) == 0
    assert s.carregar(pasta_config).directory != str(tmp_path / "novas")
    perfil = os.path.join(pasta_config, "perfis", "estudio")
    assert s.carregar(perfil).directory == str(tmp_path / "novas")


def test_assistente_acessivel_pela_cli(pasta_config, monkeypatch):
    respostas = iter([""] * 24)
    monkeypatch.setattr("builtins.input", lambda prompt="": next(respostas))
    monkeypatch.setattr("amazon_dl.cli.login.getpass.getpass", lambda prompt="": "")
    assert main(["config", "reset"]) == 0
    assert os.path.isfile(s.caminho_config(pasta_config))


def test_comandos_locais_executam(pasta_config, tmp_path, capsys):
    faixa = _flac(
        tmp_path / "faixa.flac", TITLE="Titulo", ARTIST="Artista", ALBUM="Album",
        TRACKNUMBER="1", LYRICS="letra",
    )
    assert main(["inspect", str(faixa)]) == 0
    assert "Titulo" in capsys.readouterr().out
    assert main(["inspect", str(tmp_path / "nao-existe.flac")]) == 1
    assert main(["artists", str(tmp_path)]) == 0
    assert "Artista: 1" in capsys.readouterr().out
    assert main(["lyrics", str(tmp_path)]) == 0
    assert (tmp_path / "faixa.lrc").is_file()
    assert main(["sync-db", str(tmp_path)]) == 0
    assert os.path.isfile(os.path.join(pasta_config, "catalogo-local.json"))
    assert main(["retry", str(tmp_path)]) == 0
    (tmp_path / "album.missing.txt").write_text("B000000001\n", encoding="utf-8")
    assert main(["retry", str(tmp_path)]) == 1
    assert main(["perfil", "estudio"]) == 0
    assert main(["perfis"]) == 0
    assert "estudio" in capsys.readouterr().out


def test_cleanup_e_organize(pasta_config, tmp_path):
    faixa = _flac(tmp_path / "a.flac", TITLE="Titulo", ARTIST="Artista", ALBUM="Album")
    temporario = tmp_path / "x.flac.part"
    temporario.write_bytes(b"x")
    assert main(["cleanup", str(tmp_path)]) == 0
    assert temporario.exists()
    assert main(["cleanup", str(tmp_path), "--apagar"]) == 0
    assert not temporario.exists()
    assert main(["organize", str(tmp_path), "--dry-run"]) == 0
    assert faixa.exists()
    assert main(["organize", str(tmp_path)]) == 0
    assert (tmp_path / "Artista" / "Album" / "Titulo.flac").is_file()


def test_tags_multi(pasta_config, tmp_path):
    faixa = _flac(tmp_path / "faixa.flac", ARTIST="A; B")
    assert main(["tags", str(tmp_path), "--multi-tags"]) == 0
    assert FLAC(str(faixa))["ARTIST"] == ["A", "B"]


def test_config_aceita_percentual(pasta_config, tmp_path):
    destino = str(tmp_path / "100% FLAC")
    assert main(["config", "set", "directory", destino]) == 0
    assert s.carregar(pasta_config).directory == destino
    assert s.definir("directory", str(tmp_path / "%(arquivo)s"), pasta_config)
    assert s.carregar(pasta_config).directory.endswith("%(arquivo)s")


def test_modulo_propaga_codigo(pasta_config):
    env = dict(os.environ, AMAZON_MUSIC_ULTRA_CONFIG_DIR=pasta_config)
    resultado = subprocess.run(
        [sys.executable, "-m", "amazon_dl", "config", "get", "nao_existe"],
        capture_output=True, text=True, env=env, check=False,
    )
    assert resultado.returncode == 1


def test_completion_executavel(capsys):
    assert main(["completion", "bash"]) == 0
    saida = capsys.readouterr().out
    assert saida.startswith("complete -W") and "sync-playlist" in saida and "perfis" in saida
    assert main(["completion", "powershell"]) == 1


def test_link_quebrado_nao_derruba(tmp_path):
    _flac(tmp_path / "boa.flac", TITLE="T")
    os.symlink(tmp_path / "removida.flac", tmp_path / "quebrado.flac")
    assert len(listar_audio(str(tmp_path))) == 1
    assert stats(str(tmp_path))["arquivos"] == 1
    assert duplicatas(str(tmp_path)) == {}


def test_cookie_nasce_restrito_e_login_oculto(pasta_config, monkeypatch):
    caminho = auth.salvar_cookie("a=b", pasta_config)
    os.chmod(caminho, 0o644)
    auth.salvar_cookie("a=c", pasta_config)
    assert stat.S_IMODE(os.stat(caminho).st_mode) == 0o600
    monkeypatch.setattr("amazon_dl.cli.login.getpass.getpass", lambda prompt="": "session-id=x")
    respostas = iter(["trocar", "com.br"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(respostas))
    assert main(["login", "--cookie"]) == 0
    assert auth.carregar_cookie(pasta_config) == "session-id=x"
    with pytest.raises(SystemExit):
        main(["login", "--cookie", "x=y"])


def test_cleanup_nao_apaga_tmp_alheio(pasta_config, tmp_path):
    sobra = tmp_path / "faixa.flac.part"
    alheio = tmp_path / "sessao-de-edicao.tmp"
    sobra.write_bytes(b"x")
    alheio.write_bytes(b"x")
    assert main(["cleanup", str(tmp_path), "--apagar"]) == 0
    assert not sobra.exists() and alheio.exists()


def test_cookie_sem_fchmod_preserva_anterior(pasta_config, monkeypatch):
    auth.salvar_cookie("a=antigo", pasta_config)
    monkeypatch.delattr("os.fchmod", raising=False)
    auth.salvar_cookie("a=novo", pasta_config)
    assert auth.carregar_cookie(pasta_config) == "a=novo"


def test_letra_mp3_uslt_e_m4a(pasta_config, tmp_path):
    from mutagen.id3 import ID3, USLT
    from mutagen.mp4 import MP4

    mp3 = tmp_path / "faixa.mp3"
    mp3.write_bytes((b"\xff\xfb\x90\x00" + bytes(413)) * 4)
    tags = ID3()
    tags.add(USLT(encoding=3, lang="por", desc="", text="letra mp3"))
    tags.save(str(mp3))
    assert main(["lyrics", str(tmp_path)]) == 0
    assert (tmp_path / "faixa.lrc").read_text(encoding="utf-8").strip() == "letra mp3"

    # M4A mínimo via mutagen: cria tags num arquivo MP4 vazio não é
    # trivial; cobre a leitura nativa com objeto falso mínimo.
    from amazon_dl.biblioteca import local

    class _Audio:
        tags = {"\xa9lyr": ["letra m4a"]}

    monkeypatch_file = local.letra_embutida
    assert monkeypatch_file is not None
    import mutagen

    original = mutagen.File
    mutagen.File = lambda caminho, easy=False: _Audio() if not easy else None
    try:
        assert local.letra_embutida(str(tmp_path / "x.m4a")) == "letra m4a"
    finally:
        mutagen.File = original
    assert MP4 is not None


def test_organize_lrc_colisao_e_link(pasta_config, tmp_path):
    faixa = _flac(tmp_path / "a.flac", TITLE="Titulo", ARTIST="Artista", ALBUM="Album")
    (tmp_path / "a.lrc").write_text("letra", encoding="utf-8")
    copia = _flac(tmp_path / "b.flac", TITLE="Titulo", ARTIST="Artista", ALBUM="Album")
    assert main(["organize", str(tmp_path), "--dry-run"]) == 1  # colisão prevista
    assert faixa.exists() and copia.exists()
    copia.unlink()
    assert main(["organize", str(tmp_path)]) == 0
    assert (tmp_path / "Artista" / "Album" / "Titulo.flac").is_file()
    assert (tmp_path / "Artista" / "Album" / "Titulo.lrc").is_file()

    acervo = tmp_path.parent / f"{tmp_path.name}-acervo"
    real = _flac(acervo / "real.flac", TITLE="Outra", ARTIST="Artista", ALBUM="Album")
    link = tmp_path / "link.flac"
    os.symlink(os.path.relpath(real, tmp_path), link)
    assert main(["organize", str(tmp_path)]) == 0
    destino = tmp_path / "Artista" / "Album" / "Outra.flac"
    assert destino.is_file() and os.path.isfile(destino)


def test_inspect_corrompido_nao_derruba(pasta_config, tmp_path, capsys):
    (tmp_path / "01.flac").write_bytes(b"fLaC" + bytes([0x80]) + (34).to_bytes(3, "big") + bytes(10))
    _flac(tmp_path / "02.flac", TITLE="Boa", ARTIST="Artista")
    assert main(["inspect", str(tmp_path)]) == 1
    saida = capsys.readouterr()
    assert "Boa" in saida.out and "01.flac" in saida.err
