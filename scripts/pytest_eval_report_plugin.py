"""Write pytest's actual deselected-test count for the report emitter."""

import json
import os


_DESELECTED = 0


def pytest_deselected(items):
    global _DESELECTED
    _DESELECTED += len(items)


def pytest_sessionfinish(session, exitstatus):
    output_path = os.environ.get("EVAL_REPORT_PYTEST_DESELECTED_FILE")
    if not output_path:
        return
    with open(output_path, "w", encoding="utf-8") as output:
        json.dump({"deselected": _DESELECTED}, output)
        output.write("\n")
