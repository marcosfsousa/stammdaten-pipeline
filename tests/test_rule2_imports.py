"""Rule 2's source-level guards (D16, D24, D28): the LLM side of the package is
a named set of modules, and no other module reaches it, directly or through
another package module, imports by name at run time, or imports a network
module. The full run with sockets disabled stays in test_pipeline.py: it checks
the run, not the source."""

import ast
from pathlib import Path

import pytest

import stammdaten

PACKAGE_DIR = Path(stammdaten.__file__).parent
# stammdaten.eval.__main__ is the eval with the LLM step (D32); the harness it drives stays deterministic.
LLM_SIDE = {"stammdaten.llm", "stammdaten.propose", "stammdaten.eval.__main__"}


def module_name(path: Path) -> str:
    parts = path.relative_to(PACKAGE_DIR.parent).with_suffix("").parts
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


MODULES = {module_name(p): p for p in sorted(PACKAGE_DIR.rglob("*.py"))}
DETERMINISTIC = sorted(set(MODULES) - LLM_SIDE)


def imports_of(source: str, name: str, is_package: bool, known: set[str]) -> set[str]:
    """Package modules that running `source` as module `name` imports directly,
    parent packages included, since importing a.b.c runs a and a.b first."""
    package = name if is_package else name.rpartition(".")[0]
    found = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            targets = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = package.split(".")
                base = base[:len(base) - (node.level - 1)]
                stem = ".".join(base + ([node.module] if node.module else []))
            else:
                stem = node.module
            targets = [stem] + [f"{stem}.{alias.name}" for alias in node.names]
        else:
            continue
        for target in targets:
            parts = target.split(".")
            found |= {".".join(parts[:i]) for i in range(1, len(parts) + 1)}
    return found & known


def direct_imports(name: str) -> set[str]:
    path = MODULES[name]
    return imports_of(path.read_text(encoding="utf-8"), name, path.name == "__init__.py", set(MODULES))


def closure(name: str) -> set[str]:
    seen, todo = set(), [name]
    while todo:
        for imported in direct_imports(todo.pop()) - seen:
            seen.add(imported)
            todo.append(imported)
    return seen - {name}


# --- the named LLM side


def test_the_llm_side_exists_in_the_package():
    assert LLM_SIDE <= set(MODULES)


def test_the_package_has_deterministic_modules_to_check():
    assert {"stammdaten.pipeline", "stammdaten.rows", "stammdaten.store", "stammdaten.ameise",
            "stammdaten.reader", "stammdaten.__main__", "stammdaten.eval.metrics",
            "stammdaten.eval.harness", "stammdaten.confirm", "stammdaten.review"} <= set(DETERMINISTIC)


# --- the import resolver finds every form of import, so a pass is not vacuous

KNOWN = {"stammdaten", "stammdaten.llm", "stammdaten.store", "stammdaten.eval", "stammdaten.eval.harness"}


@pytest.mark.parametrize("source, name, is_package", [
    ("import stammdaten.llm", "stammdaten.store", False),
    ("import stammdaten.llm as model", "stammdaten.store", False),
    ("from stammdaten import llm", "stammdaten.store", False),
    ("from stammdaten.llm import GroqLLM", "stammdaten.store", False),
    ("from . import llm", "stammdaten.store", False),
    ("from .llm import GroqLLM", "stammdaten.store", False),
    ("from .. import llm", "stammdaten.eval.harness", False),
    ("from ..llm import GroqLLM", "stammdaten.eval.harness", False),
    ("from ..llm import GroqLLM", "stammdaten.eval", True),
    ("def later():\n    from stammdaten.llm import GroqLLM\n", "stammdaten.store", False),
])
def test_the_resolver_finds_an_import_of_the_llm_module(source, name, is_package):
    assert "stammdaten.llm" in imports_of(source, name, is_package, KNOWN)


def test_the_resolver_does_not_find_an_import_that_is_not_there():
    assert "stammdaten.llm" not in imports_of("from stammdaten import store", "stammdaten.eval.harness",
                                              False, KNOWN)


def test_the_closure_follows_imports_through_other_package_modules():
    # pipeline reaches provenance only through store
    assert "stammdaten.provenance" not in direct_imports("stammdaten.pipeline")
    assert "stammdaten.provenance" in closure("stammdaten.pipeline")


# --- rule 2


@pytest.mark.parametrize("name", DETERMINISTIC)
def test_no_deterministic_module_reaches_the_llm_side(name):
    assert closure(name) & LLM_SIDE == set()


@pytest.mark.parametrize("name", DETERMINISTIC)
def test_no_deterministic_module_imports_by_name_at_run_time(name):
    # importlib or __import__ would get past the resolver above
    source = MODULES[name].read_text(encoding="utf-8")
    tree = ast.parse(source)
    assert "importlib" not in imports_of(source, name, False, {"importlib"})
    assert not any(isinstance(node, ast.Name) and node.id == "__import__" for node in ast.walk(tree))


NETWORK_MODULES = {"socket", "ssl", "http", "urllib", "requests", "httpx", "aiohttp", "groq", "openai", "anthropic"}


def network_imports(source: str) -> set[str]:
    tree = ast.parse(source)
    imported = {alias.name.split(".")[0] for node in ast.walk(tree)
                if isinstance(node, ast.Import) for alias in node.names}
    imported |= {node.module.split(".")[0] for node in ast.walk(tree)
                 if isinstance(node, ast.ImportFrom) and node.module}
    return imported & NETWORK_MODULES


# the network scan finds every form of import, so a pass is not vacuous


@pytest.mark.parametrize("source", [
    "import socket",
    "import urllib.request",
    "import json, ssl",
    "import httpx as client",
    "from http import client",
    "from urllib.request import urlopen",
    "def later():\n    import groq\n",
])
def test_the_network_scan_finds_a_network_import(source):
    assert network_imports(source)


def test_the_network_scan_does_not_find_an_import_that_is_not_there():
    assert network_imports("import json\nfrom stammdaten import store\nfrom . import reader") == set()


@pytest.mark.parametrize("name", DETERMINISTIC)
def test_no_deterministic_module_imports_a_network_or_llm_module(name):
    assert network_imports(MODULES[name].read_text(encoding="utf-8")) == set()
