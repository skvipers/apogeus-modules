"""Helpers for running the public module tests against a local Apogeus checkout."""
import importlib.util
import os
import shutil
import sys
from pathlib import Path


MODULES = Path(__file__).resolve().parents[1] / "modules"
CORE_ROOT = Path(os.environ.get("APOGEUS_CORE_ROOT", MODULES.parent.parent / "server")).resolve()
if not (CORE_ROOT / "apogeus/app.py").is_file():
    raise RuntimeError("Set APOGEUS_CORE_ROOT to an Apogeus server checkout, or place it in ../server.")
sys.path.insert(0, str(CORE_ROOT))

from apogeus.llm.providers import Completion, Provider


def load_module(module_id):
    path = MODULES / module_id / "module.py"
    spec = importlib.util.spec_from_file_location(f"tested_{module_id}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def plugin_home(path, *module_ids):
    home = Path(path)
    for mid in module_ids:
        target = home / "plugins" / mid
        if not target.exists():
            shutil.copytree(MODULES / mid, target, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    return home


class Scripted(Provider):
    """Отвечает по очереди заготовками; запоминает запросы."""
    name = "scripted"

    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    def complete(self, system, prompt):
        self.calls.append((system, prompt))
        return Completion(self.replies.pop(0) if self.replies else "конец", self.name)
