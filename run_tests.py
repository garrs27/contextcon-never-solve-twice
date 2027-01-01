"""Stdlib test runner: python3 run_tests.py (no pytest needed)."""
import importlib.util, traceback
spec = importlib.util.spec_from_file_location("test_app", "tests/test_app.py")
mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
tests = [(n, getattr(mod, n)) for n in dir(mod) if n.startswith("test_")]
failed = 0
for name, fn in sorted(tests):
    try: fn(); print("PASS", name)
    except Exception: failed += 1; print("FAIL", name); traceback.print_exc()
print(f"{len(tests)-failed}/{len(tests)} tests passed")
raise SystemExit(1 if failed else 0)
