#!/usr/bin/env python3
"""Build and validate a shared evaluation report from test-runner summaries."""

import argparse
import json
import os
import platform
import re
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path


DEFAULT_SCHEMA = (
    Path(__file__).resolve().parents[1] / "schemas" / "eval_report.schema.json"
)


def _type_matches(value, expected):
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "string":
        return isinstance(value, str)
    if expected == "null":
        return value is None
    return False


def _matches_schema(value, schema):
    if "allOf" in schema and not all(
        _matches_schema(value, option) for option in schema["allOf"]
    ):
        return False
    if "anyOf" in schema and not any(
        _matches_schema(value, option) for option in schema["anyOf"]
    ):
        return False

    expected_type = schema.get("type")
    if isinstance(expected_type, list):
        if not any(_type_matches(value, item) for item in expected_type):
            return False
    elif expected_type and not _type_matches(value, expected_type):
        return False

    if "const" in schema and value != schema["const"]:
        return False
    if "enum" in schema and value not in schema["enum"]:
        return False
    if (
        "minimum" in schema
        and isinstance(value, (int, float))
        and not isinstance(value, bool)
        and value < schema["minimum"]
    ):
        return False
    if (
        "minLength" in schema
        and isinstance(value, str)
        and len(value) < schema["minLength"]
    ):
        return False
    if "minItems" in schema and isinstance(value, list) and len(value) < schema["minItems"]:
        return False
    if (
        "pattern" in schema
        and isinstance(value, str)
        and re.search(schema["pattern"], value) is None
    ):
        return False
    if schema.get("format") == "date-time":
        try:
            timestamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return False
        if timestamp.utcoffset() != timedelta(0):
            return False

    if isinstance(value, dict):
        if not set(schema.get("required", ())).issubset(value):
            return False
        properties = schema.get("properties", {})
        if schema.get("additionalProperties") is False and set(value) - set(
            properties
        ):
            return False
        for key, child_schema in properties.items():
            if key in value and not _matches_schema(value[key], child_schema):
                return False

    if isinstance(value, list) and "items" in schema:
        if not all(_matches_schema(item, schema["items"]) for item in value):
            return False
    if "contains" in schema and (
        not isinstance(value, list)
        or not any(_matches_schema(item, schema["contains"]) for item in value)
    ):
        return False

    condition = schema.get("if")
    if condition is not None and _matches_schema(value, condition):
        if not _matches_schema(value, schema.get("then", {})):
            return False
    return True


def validate_report(report, schema):
    if not _matches_schema(report, schema):
        raise ValueError("report does not satisfy the evaluation-report schema")


def _nonnegative_count(value, field):
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError("{} must be a non-negative integer".format(field))
    return value


def _suite_status(passed, failed, skipped, deselected, runner_failed=False):
    total = passed + failed + skipped
    if failed or runner_failed:
        return "fail"
    if skipped or deselected:
        return "partial"
    if total == 0:
        return "not_run"
    return "pass"


def _default_notes(runner, failed, skipped, deselected, runner_failed=False):
    notes = []
    if failed:
        notes.append(
            "{} summary reports {} failed test(s); failure details are not "
            "included in this report.".format(runner, failed)
        )
    if runner_failed and not failed:
        notes.append(
            "{} reports a failed test suite without a failed-test count.".format(
                runner
            )
        )
    if skipped:
        notes.append(
            "{} summary reports {} skipped test(s); reasons are not included "
            "in this report.".format(runner, skipped)
        )
    if deselected:
        notes.append(
            "{} summary reports {} deselected test(s); reasons are not "
            "included in this report.".format(runner, deselected)
        )
    if not notes and runner_failed:
        notes.append("{} reports a failed test suite.".format(runner))
    return " ".join(notes) or None


def _make_suite(name, runner, counts, notes, runner_failed=False):
    passed = counts["passed"]
    failed = counts["failed"]
    skipped = counts["skipped"]
    deselected = counts["deselected"]
    status = _suite_status(passed, failed, skipped, deselected, runner_failed)
    suite = {
        "name": name,
        "status": status,
        "passed": passed,
        "failed": failed,
        "skipped": skipped,
        "deselected": deselected,
    }
    if notes:
        suite["notes"] = notes
    elif status in ("fail", "partial"):
        suite["notes"] = _default_notes(
            runner, failed, skipped, deselected, runner_failed
        )
    return suite


def _read_junit(path, deselected, notes):
    root = ET.parse(path).getroot()
    cases = root.findall(".//testcase")
    passed = 0
    failed = 0
    skipped = 0
    for case in cases:
        if case.find("skipped") is not None:
            skipped += 1
        elif case.find("failure") is not None or case.find("error") is not None:
            failed += 1
        else:
            passed += 1
    suite_errors = 0
    for suite in root.iter("testsuite"):
        try:
            suite_errors += int(suite.attrib.get("errors", "0"))
        except ValueError as exc:
            raise ValueError("JUnit XML has a non-integer suite error count") from exc
    counts = {
        "passed": passed,
        "failed": failed,
        "skipped": skipped,
        "deselected": deselected,
    }
    return _make_suite("pytest", "JUnit XML", counts, notes, suite_errors > 0)


def _json_count(summary, field):
    return _nonnegative_count(summary.get(field, 0), field)


def _read_test_json(path, deselected, notes):
    with open(path, encoding="utf-8") as source:
        summary = json.load(source)
    if not isinstance(summary, dict):
        raise ValueError("test JSON summary must be an object")
    if "success" in summary and not isinstance(summary["success"], bool):
        raise ValueError("test JSON summary success must be a boolean")
    summary_failed = summary.get("success") is False
    runner_failure_notes = []
    if summary_failed:
        runner_failure_notes.append("Jest/Vitest summary reports success=false")

    count_fields = (
        "numPassedTests",
        "numFailedTests",
        "numPendingTests",
        "numTodoTests",
    )
    if any(field in summary for field in count_fields):
        passed = _json_count(summary, "numPassedTests")
        failed = _json_count(summary, "numFailedTests")
        skipped = _json_count(summary, "numPendingTests") + _json_count(
            summary, "numTodoTests"
        )
        total = _json_count(summary, "numTotalTests")
        reported = passed + failed + skipped
        if "numTotalTests" in summary and total != reported:
            raise ValueError(
                "numTotalTests does not match passed, failed, pending, and todo counts"
            )
        failed_suites = _json_count(summary, "numFailedTestSuites")
        runner_failed = summary_failed or failed_suites > 0
        if failed_suites:
            runner_failure_notes.append(
                "{} test suite(s) reported failure".format(failed_suites)
            )
    elif isinstance(summary.get("testResults"), list):
        counts = {"passed": 0, "failed": 0, "skipped": 0}
        runner_failed = summary_failed
        failed_files = 0
        for result in summary["testResults"]:
            if not isinstance(result, dict):
                raise ValueError("each testResults item must be an object")
            if result.get("status") == "failed":
                runner_failed = True
                failed_files += 1
            for assertion in result.get("assertionResults", []):
                if not isinstance(assertion, dict):
                    raise ValueError("each assertionResults item must be an object")
                status = assertion.get("status")
                if status == "passed":
                    counts["passed"] += 1
                elif status == "failed":
                    counts["failed"] += 1
                elif status in ("pending", "skipped", "todo"):
                    counts["skipped"] += 1
                else:
                    raise ValueError(
                        "unsupported test assertion status: {!r}".format(status)
                    )
        passed = counts["passed"]
        failed = counts["failed"]
        skipped = counts["skipped"]
        if failed_files:
            runner_failure_notes.append(
                "{} test file(s) reported failure".format(failed_files)
            )
    else:
        raise ValueError("test JSON summary has no supported test-count fields")

    if runner_failure_notes:
        notes = "; ".join(
            note for note in (notes, "; ".join(runner_failure_notes)) if note
        )
    counts = {
        "passed": passed,
        "failed": failed,
        "skipped": skipped,
        "deselected": deselected,
    }
    return _make_suite(
        "jest/vitest", "Jest/Vitest JSON", counts, notes, runner_failed
    )


def _resolve(explicit, environment, label):
    value = explicit or os.environ.get(environment)
    if not value:
        raise ValueError(
            "{} is required (pass the option or set {}).".format(label, environment)
        )
    return value


def _parse_args(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--junit-xml", help="pytest JUnit XML output")
    parser.add_argument("--jest-json", help="Jest/Vitest JSON summary")
    parser.add_argument(
        "--pytest-deselected",
        type=int,
        help="deselected count reported by pytest (JUnit XML omits this count)",
    )
    parser.add_argument(
        "--pytest-deselected-file",
        help="JSON file written by pytest_eval_report_plugin",
    )
    parser.add_argument("--pytest-notes", help="explain pytest skips/deselections")
    parser.add_argument("--jest-notes", help="explain Jest/Vitest skips/deselections")
    parser.add_argument("--repo", help="owner/name (default: GITHUB_REPOSITORY)")
    parser.add_argument("--commit-sha", help="commit SHA (default: GITHUB_SHA)")
    parser.add_argument("--ref", help="git ref (default: GITHUB_REF)")
    parser.add_argument("--runner-os", help="runner OS (default: RUNNER_OS)")
    parser.add_argument(
        "--language",
        help="runner language (default: EVAL_REPORT_LANGUAGE, then inferred)",
    )
    parser.add_argument(
        "--language-version",
        help="language version (default: EVAL_REPORT_LANGUAGE_VERSION, then Python version)",
    )
    parser.add_argument(
        "--abstention",
        help="what this report does not cover",
        default=(
            "Only the supplied test-runner summaries are covered; other tests, "
            "checks, and runtime behavior are not evaluated."
        ),
    )
    parser.add_argument(
        "--ci-job-status",
        choices=("success", "failure"),
        help="host CI job result; a failure is reported even if summaries pass",
    )
    parser.add_argument(
        "--schema", default=str(DEFAULT_SCHEMA), help="JSON schema path"
    )
    parser.add_argument(
        "--output", default="eval_report.json", help="report output path"
    )
    args = parser.parse_args(argv)
    if not args.junit_xml and not args.jest_json:
        parser.error("provide at least one of --junit-xml or --jest-json")
    if args.junit_xml:
        if args.pytest_deselected is not None and args.pytest_deselected_file:
            parser.error("use only one pytest deselection-count input")
        if args.pytest_deselected is None and not args.pytest_deselected_file:
            parser.error(
                "--junit-xml requires --pytest-deselected or "
                "--pytest-deselected-file; JUnit does not record deselections"
            )
        if args.pytest_deselected is not None and args.pytest_deselected < 0:
            parser.error("--pytest-deselected must be a non-negative integer")
    elif args.pytest_deselected is not None or args.pytest_deselected_file:
        parser.error("pytest deselection counts require --junit-xml")
    if not args.abstention.strip():
        parser.error("--abstention must be a non-empty string")
    return args


def _read_deselected_count(args):
    if not args.junit_xml:
        return 0
    if args.pytest_deselected is not None:
        return _nonnegative_count(args.pytest_deselected, "--pytest-deselected")
    with open(args.pytest_deselected_file, encoding="utf-8") as source:
        summary = json.load(source)
    if not isinstance(summary, dict) or set(summary) != {"deselected"}:
        raise ValueError(
            "pytest deselection file must contain only a 'deselected' count"
        )
    return _nonnegative_count(summary["deselected"], "deselected")


def _runner_info(args):
    language = (
        args.language
        or os.environ.get("EVAL_REPORT_LANGUAGE")
        or ("Python" if args.junit_xml else "JavaScript")
    )
    language_version = (
        args.language_version or os.environ.get("EVAL_REPORT_LANGUAGE_VERSION")
    )
    if not language_version:
        if language.casefold() == "python":
            language_version = platform.python_version()
        else:
            raise ValueError(
                "language version is required for {}; pass --language-version "
                "or set EVAL_REPORT_LANGUAGE_VERSION.".format(language)
            )
    return {
        "os": args.runner_os or os.environ.get("RUNNER_OS") or platform.system(),
        "language": language,
        "language_version": language_version,
    }


def main(argv=None):
    args = _parse_args(argv)
    try:
        suites = []
        if args.junit_xml:
            suites.append(
                _read_junit(
                    args.junit_xml, _read_deselected_count(args), args.pytest_notes
                )
            )
        if args.jest_json:
            suites.append(_read_test_json(args.jest_json, 0, args.jest_notes))
        if args.ci_job_status == "failure" and not any(
            suite["status"] == "fail" for suite in suites
        ):
            suites.append(
                {
                    "name": "CI job",
                    "status": "fail",
                    "passed": 0,
                    "failed": 0,
                    "skipped": 0,
                    "deselected": 0,
                    "notes": (
                        "The CI test job reported failure even though the supplied "
                        "test summaries contain no failed test count."
                    ),
                }
            )

        statuses = [suite["status"] for suite in suites]
        if "fail" in statuses:
            overall_status = "fail"
        elif all(status == "not_run" for status in statuses):
            overall_status = "not_run"
        elif any(status in ("partial", "not_run") for status in statuses):
            overall_status = "partial"
        else:
            overall_status = "pass"

        report = {
            "schema_version": "1.0",
            "repo": _resolve(args.repo, "GITHUB_REPOSITORY", "repo"),
            "commit_sha": _resolve(args.commit_sha, "GITHUB_SHA", "commit SHA"),
            "ref": _resolve(args.ref, "GITHUB_REF", "ref"),
            "generated_at": (
                datetime.now(timezone.utc)
                .isoformat(timespec="seconds")
                .replace("+00:00", "Z")
            ),
            "runner": _runner_info(args),
            "suites": suites,
            "overall_status": overall_status,
            "abstention": args.abstention,
        }
        with open(args.schema, encoding="utf-8") as source:
            schema = json.load(source)
        validate_report(report, schema)
        with open(args.output, "w", encoding="utf-8") as output:
            json.dump(report, output, indent=2)
            output.write("\n")
    except (OSError, ET.ParseError, json.JSONDecodeError, ValueError) as exc:
        print("Error: {}".format(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
