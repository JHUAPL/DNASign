
from mitm.scramble import scramble


def test_scrambler_logic():
    original = b"ACTG" * 100
    scrambled = scramble(original)

    assert isinstance(scrambled, bytes)

    assert scrambled != original

    assert len(scrambled) == len(original)
