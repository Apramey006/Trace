import sys

import pytest

from trace_ad.settings import load_settings

_opened = None


def _hook(event, args):
    if event == "open" and _opened is not None and isinstance(args[0], (str, bytes)):
        _opened.append(args[0].decode() if isinstance(args[0], bytes) else args[0])


sys.addaudithook(_hook)


@pytest.fixture(scope="session")
def cfg():
    return load_settings()


@pytest.fixture
def opened_files():
    """Every path the interpreter opens during the test, however it is opened."""
    global _opened
    _opened = []
    yield _opened
    _opened = None
