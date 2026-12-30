"""Runs the tests of launcher/service where pytest isn't installed: python3 tests/service_runner.py FOLDER. Whatever needs a library that isn't here is
skipped by name. In a project that was handed over, plain pytest does the same."""

from contextlib import contextmanager
import importlib.util
import inspect
import os
from pathlib import Path
import re
import sys
import tempfile
import traceback
import types


class Skip(Exception):
    pass


class Patch:
    def __init__(self):
        self.old = {}

    def setenv(self, name, value):
        self.old.setdefault(name, os.environ.get(name))
        os.environ[name] = value

    def undo(self):
        for name, value in self.old.items():
            os.environ.pop(name, None) if value is None else os.environ.__setitem__(name, value)


def importorskip(name):
    if not importlib.util.find_spec(name):
        raise Skip(name)
    return importlib.import_module(name)


@contextmanager
def raises(kind, match=None):
    said = types.SimpleNamespace(value=None)
    try:
        yield said
    except kind as error:
        said.value = error
        assert not match or re.search(match, str(error)), error
        return
    raise AssertionError("Nothing was raised.")


def parametrize(name, values):
    def give(test):
        test.given = (name, values)
        return test
    return give


def main(root, only=()):
    sys.path[:0] = [str(root / "src"), str(root / "tests")]
    sys.dont_write_bytecode = True
    pytest = types.ModuleType("pytest")
    pytest.__spec__ = importlib.util.spec_from_loader("pytest", None)
    pytest.importorskip, pytest.raises, pytest.fixture, pytest.mark = importorskip, raises, lambda f: f, types.SimpleNamespace(parametrize=parametrize)
    sys.modules["pytest"] = pytest
    good, bad, skipped = 0, 0, []
    for file in sorted(f for f in (root / "tests").glob("test_*.py") if not only or f.stem in only):
        spec = importlib.util.spec_from_file_location(file.stem, file)
        module = importlib.util.module_from_spec(spec)
        try:
            spec.loader.exec_module(module)
        except (Skip, ModuleNotFoundError) as missing:
            skipped.append(f"{file.stem} ({missing})")
            continue
        for name, test in list(vars(module).items()):
            if not name.startswith("test_") or not callable(test):
                continue
            for value in getattr(test, "given", (None, [None]))[1]:
                patch = Patch()
                with tempfile.TemporaryDirectory() as folder:
                    try:
                        test(**{k: {"tmp_path": Path(folder), "monkeypatch": patch}.get(k, value) for k in inspect.signature(test).parameters})
                        good += 1
                    except (Skip, ModuleNotFoundError) as missing:
                        skipped.append(f"{name} ({missing})")
                    except Exception:
                        bad += 1
                        print("FAILED", file.stem, name)
                        traceback.print_exc(limit=-3)
                    finally:
                        patch.undo()
    print(f"{good} passed, {bad} failed, skipped: {', '.join(skipped) or 'none'}")
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]).resolve(), sys.argv[2:]))
