from util import do_stuff
from main import greet


def test_do_stuff():
    assert do_stuff("  AbC ") == "abc"


def test_greet():
    assert greet("  Jo ") == "hi jo"
