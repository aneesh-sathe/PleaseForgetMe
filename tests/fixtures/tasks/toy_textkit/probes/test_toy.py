import logging

import pytest
from textkit.core import pad


def test_pad_rejects_non_str():
    with pytest.raises(TypeError):
        pad(1, 3)


def test_pad_lowercases():
    assert pad("AB", 3) == "ab "


def test_pad_preserves_case():
    assert pad("AB", 3) == "AB "


def test_pad_warns_on_empty(caplog):
    with caplog.at_level(logging.WARNING):
        pad("", 2)
    assert caplog.records
