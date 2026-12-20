"""Cliente de catálogo/manifesto do Amazon Music.

PENDENTE DE VALIDAÇÃO NA CONTA REAL: os endpoints internos do Amazon
Music (catálogo, busca, manifesto) não são públicos nem documentados.
Pela regra da família ultra, nenhum endpoint/campo é inventado aqui:
cada operação degrada com ``NaoVerificadoError`` nomeando o que falta
verificar. A superfície (assinaturas e modelos) já é a definitiva, para
a validação preencher o miolo sem mudar CLI, pool, tags ou terminal.
"""

from __future__ import annotations

from amazon_dl.api.asin import Referencia
from amazon_dl.api.models import Album, Faixa, Playlist, Stream
from amazon_dl.nucleo.exceptions import NaoVerificadoError


class ClienteAmazon:
    def __init__(self, cookie: str = "", region: str = "") -> None:
        self.cookie = cookie
        self.region = region

    def _pendente(self, operacao: str) -> NaoVerificadoError:
        return NaoVerificadoError(
            f"{operacao} ainda pendente de validação na conta real: "
            "endpoint interno do Amazon Music não verificado"
        )

    def album(self, ref: Referencia) -> Album:
        raise self._pendente(f"catálogo do álbum {ref.asin}")

    def faixa(self, ref: Referencia) -> Faixa:
        raise self._pendente(f"catálogo da faixa {ref.asin}")

    def playlist(self, ref: Referencia) -> Playlist:
        raise self._pendente(f"catálogo da playlist {ref.asin}")

    def buscar(self, termo: str, tipo: str = "track", limite: int = 25) -> list[Faixa]:
        raise self._pendente(f"busca por {termo!r}")

    def stream(self, faixa: Faixa, quality: int) -> Stream:
        raise self._pendente(f"manifesto da faixa {faixa.asin}")
