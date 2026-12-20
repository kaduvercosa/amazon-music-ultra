"""AES-128 em modo CTR, Python puro (fallback sem dependência compilada).

A descriptografia CENC é AES-128-CTR. Quando ``cryptography`` está
instalado (extra ``[widevine]``, ou o a-Shell do Eduardo, que já o
traz para o qobuz), o caminho rápido é ele; sem ele, este módulo
descriptografa igual, só mais devagar -- o núcleo continua instalável
no iPhone sem compilar nada. S-box gerada pelo algoritmo (inverso no
GF(2^8) + transformação afim), sem tabela copiada de fora.
"""

from __future__ import annotations


def _multiplicar(a: int, b: int) -> int:
    resultado = 0
    while b:
        if b & 1:
            resultado ^= a
        a = ((a << 1) ^ (0x1B if a & 0x80 else 0)) & 0xFF
        b >>= 1
    return resultado


def _inverso(a: int) -> int:
    if a == 0:
        return 0
    # a^254 no GF(2^8) é o inverso multiplicativo.
    resultado = 1
    base = a
    expoente = 254
    while expoente:
        if expoente & 1:
            resultado = _multiplicar(resultado, base)
        base = _multiplicar(base, base)
        expoente >>= 1
    return resultado


def _gerar_sbox() -> tuple[int, ...]:
    caixa = []
    for valor in range(256):
        inverso = _inverso(valor)
        s = inverso
        for giro in (1, 2, 3, 4):
            s ^= ((inverso << giro) | (inverso >> (8 - giro))) & 0xFF
        caixa.append((s ^ 0x63) & 0xFF)
    return tuple(caixa)


_SBOX = _gerar_sbox()
_RCON = (0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1B, 0x36)


def _expandir_chave(chave: bytes) -> list[bytes]:
    if len(chave) != 16:
        raise ValueError("chave AES-128 precisa de 16 bytes")
    palavras = [list(chave[i : i + 4]) for i in range(0, 16, 4)]
    for i in range(4, 44):
        anterior = list(palavras[i - 1])
        if i % 4 == 0:
            anterior = [
                _SBOX[anterior[1]] ^ _RCON[i // 4 - 1],
                _SBOX[anterior[2]],
                _SBOX[anterior[3]],
                _SBOX[anterior[0]],
            ]
        palavras.append([a ^ b for a, b in zip(palavras[i - 4], anterior, strict=True)])
    return [
        bytes(byte for palavra in palavras[rodada * 4 : rodada * 4 + 4] for byte in palavra)
        for rodada in range(11)
    ]


def _cifrar_bloco(bloco: bytes, chaves_rodada: list[bytes]) -> bytes:
    # Estado em ordem de coluna, como no padrão (índice = linha + 4*coluna).
    estado = [b ^ k for b, k in zip(bloco, chaves_rodada[0], strict=True)]
    for rodada in range(1, 11):
        estado = [_SBOX[b] for b in estado]
        # ShiftRows: linha r gira r posições à esquerda
        # (índice do estado = linha + 4*coluna).
        estado = [
            estado[linha + 4 * ((coluna + linha) % 4)]
            for coluna in range(4)
            for linha in range(4)
        ]
        if rodada < 10:
            misturado = [0] * 16
            for coluna in range(4):
                a = estado[coluna * 4 : coluna * 4 + 4]
                misturado[coluna * 4 + 0] = (
                    _multiplicar(a[0], 2) ^ _multiplicar(a[1], 3) ^ a[2] ^ a[3]
                )
                misturado[coluna * 4 + 1] = (
                    a[0] ^ _multiplicar(a[1], 2) ^ _multiplicar(a[2], 3) ^ a[3]
                )
                misturado[coluna * 4 + 2] = (
                    a[0] ^ a[1] ^ _multiplicar(a[2], 2) ^ _multiplicar(a[3], 3)
                )
                misturado[coluna * 4 + 3] = (
                    _multiplicar(a[0], 3) ^ a[1] ^ a[2] ^ _multiplicar(a[3], 2)
                )
            estado = misturado
        estado = [b ^ k for b, k in zip(estado, chaves_rodada[rodada], strict=True)]
    return bytes(estado)


def aes_ctr_puro(dados: bytes, chave: bytes, iv: bytes) -> bytes:
    """AES-128-CTR (contador big-endian de 128 bits, como no CENC)."""
    if len(iv) != 16:
        raise ValueError("IV do AES-CTR precisa de 16 bytes")
    chaves = _expandir_chave(chave)
    contador = int.from_bytes(iv, "big")
    saida = bytearray()
    for inicio in range(0, len(dados), 16):
        fluxo = _cifrar_bloco(contador.to_bytes(16, "big"), chaves)
        trecho = dados[inicio : inicio + 16]
        saida += bytes(b ^ f for b, f in zip(trecho, fluxo, strict=False))
        contador = (contador + 1) % (1 << 128)
    return bytes(saida)


def aes_ctr(dados: bytes, chave: bytes, iv: bytes) -> bytes:
    """AES-128-CTR: ``cryptography`` se houver, senão o caminho puro."""
    try:
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    except ImportError:
        return aes_ctr_puro(dados, chave, iv)
    cifrador = Cipher(algorithms.AES(chave), modes.CTR(iv)).encryptor()
    return cifrador.update(dados) + cifrador.finalize()
