"""Run offline tests only. Game scenarios use Skyrim Autotest separately.

    python development/src/test/run.py                all offline tests
    python development/src/test/run.py unit           algorithms and contracts
    python development/src/test/run.py integration    adapters and cross-module checks
    python development/src/test/run.py test_tri.py    a file pattern in either group
"""
import os
import sys
import unittest

# The checks compare message texts word for word, so their language is set here instead of
# being taken from the machine: otherwise the suite would pass for one person and fail for
# another. setdefault, not assignment - a run that deliberately asks for another language
# from the outside keeps it.
os.environ.setdefault("MORPHBENCH_LANG", "en")

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "../../..")))
if HERE not in sys.path:
    sys.path.insert(0, HERE)


def _modules(suite, acc: set) -> set:
    """Module names of every check in the suite: that is how many "suites" have been run."""
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            _modules(item, acc)
        else:
            acc.add(item.__class__.__module__)
    return acc


def main(argv) -> int:
    groups = ("unit", "integration")
    args = argv[1:]
    if args and args[0] in groups:
        groups = (args.pop(0),)
    if len(args) > 1:
        raise SystemExit(__doc__)
    pattern = args[0] if args else "test_*.py"
    suite = unittest.TestSuite()
    for group in groups:
        folder = os.path.join(HERE, group)
        suite.addTests(unittest.TestLoader().discover(folder, pattern=pattern, top_level_dir=folder))
    if not suite.countTestCases():
        raise SystemExit("No offline tests matched " + pattern)
    modules = _modules(suite, set())
    result = unittest.TextTestRunner(stream=sys.stdout, verbosity=2).run(suite)

    broken = {t.__class__.__module__ for t, _ in result.failures + result.errors}
    print()
    print("=" * 78)
    print("suites: %d, broken: %d, checks: %d, failures: %d, errors: %d, skipped: %d"
          % (len(modules), len(broken), result.testsRun, len(result.failures),
             len(result.errors), len(result.skipped)))
    if broken:
        print("broken suites: %s" % ", ".join(sorted(broken)))
    return 1 if (result.failures or result.errors) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
