from util import normalize_name
from main import greet


def test_normalize_name():
    assert normalize_name("  AbC ") == "abc"


def test_greet():
    assert greet("  Jo ") == "hi jo"
