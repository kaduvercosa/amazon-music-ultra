import pytest

from amazon_dl.api.asin import eh_asin, parse_referencia

pytestmark = pytest.mark.unit


def test_album_com_track():
    ref = parse_referencia("https://music.amazon.com.br/albums/B077FLX9ZQ?trackAsin=B077F6QG2S")
    assert (ref.tipo, ref.asin, ref.track_asin) == ("album", "B077FLX9ZQ", "B077F6QG2S")


def test_playlist_e_asin_pelado():
    assert parse_referencia("https://music.amazon.com/playlists/B0FBL3CC8M").tipo == "playlist"
    assert parse_referencia("b077flx9zq").asin == "B077FLX9ZQ"
    assert eh_asin("B077FLX9ZQ") and not eh_asin("curto")


def test_url_estranha_erro_claro():
    with pytest.raises(ValueError):
        parse_referencia("https://example.com/albums/B077FLX9ZQ")
