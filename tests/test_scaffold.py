"""Scaffold sanity check — replaced by real tests as phases land."""

import v2v_agent


def test_package_imports() -> None:
    assert v2v_agent.__version__
