"""Colagem da URL final do OAuth no terminal (a-Shell incluído).

Regressão do aparelho real: colar a URL longa no a-Shell bugava com
a leitura em modo canônico do getpass. A leitura em modo cru precisa
aceitar a colagem em rajadas, com quebra de linha no meio e com os
marcadores de colagem do terminal, sem ecoar o segredo. Só URLs
falsas aqui; nenhum código de verdade.
"""

from __future__ import annotations

import os
import sys
import threading
from urllib.parse import quote

import pytest

from amazon_dl.api import oauth
from amazon_dl.cli import login as login_mod
from amazon_dl.nucleo.exceptions import AuthError

pytestmark = pytest.mark.skipif(
    sys.platform.startswith("win"), reason="terminal POSIX (pty) só fora do Windows"
)

CODIGO_FALSO = "codigo-falso-de-teste"
URL_LONGA_FALSA = (
    "https://www.amazon.com/ap/maplanding?openid.assoc_handle=amzn_tiburon_na"
    "&openid.claimed_id=https%3A%2F%2Fwww.amazon.com%2Fap%2Fid%2Fconta-falsa"
    "&openid.mode=id_res&openid.ns=http%3A%2F%2Fspecs.openid.net%2Fauth%2F2.0"
    f"&openid.oa2.authorization_code={CODIGO_FALSO}"
    "&openid.ns.oa2=http%3A%2F%2Fwww.amazon.com%2Fap%2Fext%2Foauth%2F2" + "&preenchimento=" + "x" * 600
)


def _colar(pedacos: list[bytes | float]) -> tuple[str, bytes]:
    """Roda a leitura oculta num pty, colando os pedaços dados."""
    mestre, escravo = os.openpty()
    resultado: dict[str, object] = {}

    def leitor() -> None:
        try:
            resultado["texto"] = login_mod._ler_oculto_tty(escravo, "Cole:\n- ")
        except BaseException as exc:  # noqa: BLE001 - o teste relança
            resultado["erro"] = exc

    fio = threading.Thread(target=leitor, daemon=True)
    fio.start()
    # Espera o prompt: só então o terminal já está em modo cru e a
    # colagem não fica presa no buffer canônico anterior.
    import select

    mostrado_inicial = b""
    while b"- " not in mostrado_inicial:
        prontos, _, _ = select.select([mestre], [], [], 5)
        assert prontos, "prompt da colagem não apareceu"
        mostrado_inicial += os.read(mestre, 4096)
    for pedaco in pedacos:
        if isinstance(pedaco, float):
            import time

            time.sleep(pedaco)
        else:
            os.write(mestre, pedaco)
    fio.join(timeout=10)
    assert not fio.is_alive(), "leitura da colagem travou"
    # Drena o que o terminal mostrou (prompt e pontinhos, sem segredo).
    os.set_blocking(mestre, False)
    mostrado = mostrado_inicial
    try:
        while True:
            trecho = os.read(mestre, 4096)
            if not trecho:
                break
            mostrado += trecho
    except OSError:
        pass
    os.close(mestre)
    os.close(escravo)
    if "erro" in resultado:
        raise resultado["erro"]  # type: ignore[misc]
    return str(resultado["texto"]), mostrado


def test_colagem_longa_inteira_sem_eco():
    texto, mostrado = _colar([URL_LONGA_FALSA.encode() + b"\r"])
    assert texto == URL_LONGA_FALSA
    assert oauth.extrair_codigo(texto) == CODIGO_FALSO
    assert CODIGO_FALSO.encode() not in mostrado
    assert "•".encode() in mostrado  # só pontinhos de progresso


def test_colagem_em_pedacos_com_quebra_no_meio():
    meio = len(URL_LONGA_FALSA) // 2
    pedacos = [
        URL_LONGA_FALSA[:100].encode(),
        URL_LONGA_FALSA[100:meio].encode() + b"\r\n",
        URL_LONGA_FALSA[meio:].encode() + b"\n",
    ]
    texto, _ = _colar(pedacos)
    assert oauth.extrair_codigo(texto) == CODIGO_FALSO


def test_colagem_sinalizada_do_terminal():
    bruto = b"\x1b[200~" + URL_LONGA_FALSA.encode() + b"\x1b[201~"
    texto, _ = _colar([bruto])
    assert texto == URL_LONGA_FALSA


def test_colagem_sinalizada_com_quebra_e_pausa_nao_trunca():
    # Regressão do review: pausa maior que a espera de continuação
    # dentro da colagem sinalizada não pode concluir antes do fim.
    meio = len(URL_LONGA_FALSA) // 2
    pedacos: list[bytes | float] = [
        b"\x1b[200~" + URL_LONGA_FALSA[:meio].encode() + b"\r\n",
        login_mod._ESPERA_CONTINUACAO + 0.3,
        URL_LONGA_FALSA[meio:].encode() + b"\x1b[201~",
    ]
    texto, _ = _colar(pedacos)
    assert oauth.extrair_codigo(texto) == CODIGO_FALSO


def test_marcador_de_fim_partido_nao_entra_na_url():
    for pedacos in (
        [b"\x1b[200~" + URL_LONGA_FALSA.encode(), b"\x1b", b"[201~"],
        [b"\x1b[200~" + URL_LONGA_FALSA.encode() + b"\x1b[20", b"1~"],
    ):
        texto, _ = _colar(list(pedacos))
        assert texto == URL_LONGA_FALSA


def test_setas_nao_inserem_letras():
    texto, _ = _colar([b"ab\x1b[Ac\x1bOBd\x1b[1;5Ae\r"])
    assert texto == "abcde"


def test_atalho_alt_letra_nao_entra_na_url():
    texto, _ = _colar([b"\x1bb" + URL_LONGA_FALSA.encode() + b"\r"])
    assert texto == URL_LONGA_FALSA


def test_esc_nao_engole_enter_nem_ctrl_c():
    texto, _ = _colar([b"abc\x1b\r"])
    assert texto == "abc"
    with pytest.raises(KeyboardInterrupt):
        _colar([b"abc\x1b\x03"])


def test_backspace_corrige_e_enter_conclui():
    texto, _ = _colar([b"abc\x7f\x7fd\r"])
    assert texto == "ad"


def test_ctrl_d_sem_nada_e_eof():
    with pytest.raises(EOFError):
        _colar([b"\x04"])


def test_ctrl_c_interrompe():
    with pytest.raises(KeyboardInterrupt):
        _colar([b"parcial\x03"])


def test_extrair_codigo_limpa_colagem_partida():
    partida = URL_LONGA_FALSA[:80] + " \n " + URL_LONGA_FALSA[80:]
    assert oauth.extrair_codigo(partida) == CODIGO_FALSO
    assert oauth.extrair_codigo(quote(URL_LONGA_FALSA, safe="")) == CODIGO_FALSO
    fragmento = "https://www.amazon.com/ap/maplanding#openid.oa2.authorization_code=" + CODIGO_FALSO
    assert oauth.extrair_codigo(fragmento) == CODIGO_FALSO


def test_extrair_codigo_erro_nao_ecoa_segredo():
    with pytest.raises(AuthError) as info:
        oauth.extrair_codigo("https://www.amazon.com/ap/maplanding?outro=" + CODIGO_FALSO)
    assert CODIGO_FALSO not in str(info.value)
