import pytest

from amazon_dl.cli import main

pytestmark = pytest.mark.unit


def test_home_e_version(capsys):
    assert main([]) == 0
    saida = capsys.readouterr().out
    assert "dl <url|asin>:" in saida and "doctor:" in saida


def test_config_show_get_set(pasta_config, capsys):
    assert main(["config", "set", "quality", "1"]) == 0
    assert main(["config", "get", "quality"]) == 0
    assert capsys.readouterr().out.strip().endswith("1")
    assert main(["config", "show", "--json"]) == 0
    assert '"quality": 1' in capsys.readouterr().out


def test_doctor_sem_login(pasta_config, capsys):
    assert main(["doctor"]) == 0
    saida = capsys.readouterr().out
    assert "Widevine" in saida and "ultra-core" in saida and "amdl login" in saida


def test_dl_dry_run_nao_exige_login(pasta_config, capsys):
    assert main(["dl", "https://music.amazon.com/albums/B077FLX9ZQ", "--dry-run"]) == 0
    assert "dry-run" in capsys.readouterr().out


def test_dl_sem_login_erro_claro(pasta_config, capsys):
    assert main(["dl", "https://music.amazon.com/albums/B077FLX9ZQ"]) == 1
    assert "sem login" in capsys.readouterr().err
