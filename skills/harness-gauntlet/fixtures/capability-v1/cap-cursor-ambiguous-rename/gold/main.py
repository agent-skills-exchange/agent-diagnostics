from util import normalize_name


def greet(name: str) -> str:
    return f"hi {normalize_name(name)}"
