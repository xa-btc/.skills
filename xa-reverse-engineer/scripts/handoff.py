#!/usr/bin/env python3
"""Freeze a case handoff and check two declared independent review records.

This verifies review coverage and byte identity, not semantic truth or reviewer
independence. It never loads target code, queries services or fabricates reviews.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys
import json

import xa_re as core

PACKAGE_PATH = "work/delivery-review/package.json"
ROLES = {"evidence", "report"}
CRITICAL_CATEGORIES = {"telemetry", "authentication", "credentials", "encryption"}
REVIEW_REQUIREMENTS = {
    "common_required_fields": {
        "package_sha256": "Exact SHA-256 of this saved package.json, computed after preparation",
        "reviewer_id": "Nonempty actual reviewer identity, distinct from author and other reviewer",
        "role": "evidence or report; exactly one reviewer of each role",
        "verdict": "pass",
        "reviewed_finding_ids": "Unique array containing every finding_ids entry, including unresolved findings",
        "evidence_ids": "Unique array of examined existing evidence_ids; evidence reviewer includes every critical finding evidence reference",
        "coverage_notes": "Nonempty explanation of performed review, scope, omissions hunt and remaining limits",
        "issues": "Array of issue objects; empty when none; unresolved blockers/high/critical issues fail",
        "critical_finding_ids": "Unique reconciled union of both reviewers' nominations, including critical_floor_finding_ids",
    },
    "issue_fields": {
        "id": "Nonempty unique issue identity within this review",
        "severity": "critical, high, medium, low or info",
        "status": "open, resolved or accepted-limit",
        "detail": "Nonempty explanation; do not put unrelated secret values in metadata",
        "blocking": "Optional boolean, defaults true for critical/high; false never waives unresolved critical/high issues",
    },
    "report_only_required_fields": {
        "summary_coverage": "Array covering each critical_finding_ids x summary_surfaces pair exactly once",
    },
    "summary_coverage_fields": {
        "finding_id": "One nominated critical finding ID",
        "deliverable": "One case-relative summary_surfaces path",
        "excerpt": "Nonempty exact substring of that frozen UTF-8 report which the reviewer asserts communicates the finding",
    },
    "boundary": "These are reviewer attestations, not generated substitutes for genuine independent analysis or automated semantic proof.",
}


class HandoffError(core.CaseError):
    """A fixed diagnostic suitable for display without echoing evidence."""


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _strings(value, label):
    if not isinstance(value, list) or any(not _text(item) for item in value) or len(set(value)) != len(value):
        raise HandoffError("Invalid or duplicate " + label)
    return set(value)


def _relative(case, value):
    return core.safe_destination(case, value).relative_to(case).as_posix()


def _state(case, deliverables):
    metadata = core.load_case(case)
    findings = core._array(case, "findings")
    evidence = core._array(case, "evidence")
    index = core.safe_destination(case, "index")
    index_paths = sorted(_relative(case, path.relative_to(case).as_posix()) for path in index.glob("*.json"))
    names = {"case.json", *index_paths, *deliverables}
    names.update(_relative(case, row["path"]) for row in evidence)
    files = {name: core.sha256_file(core.safe_destination(case, name)) for name in sorted(names)}
    return {
        "case_id": metadata["case_id"],
        "index_paths": index_paths,
        "files": files,
        "finding_ids": sorted(row["id"] for row in findings),
        "evidence_ids": sorted(row["id"] for row in evidence),
        "critical_floor_finding_ids": sorted(row["id"] for row in findings if row["category"] in CRITICAL_CATEGORIES and row["status"] in {"observed", "inferred"}),
    }


def _validated(case):
    result = core.validate_case(case, check_source=True)
    if not result["valid"] or result["source_status"] != "matches":
        raise HandoffError("Case integrity/source validation failed; inspect the case validator")
    return result


def prepare(case, deliverables, author_id, replace=False, summary_surfaces=None):
    case = core.check_path(case, must_exist=True)
    if not _text(author_id):
        raise HandoffError("A nonempty author identity is required")
    selected = sorted({_relative(case, value) for value in deliverables})
    if not {"Summary.md", "viewer.html"}.issubset(selected):
        raise HandoffError("Select both Summary.md and viewer.html as deliverables")
    if PACKAGE_PATH in selected or any(name.startswith("index/") or name == "case.json" for name in selected):
        raise HandoffError("Deliverables must be reports or viewers, not package/index files")
    summaries = sorted({_relative(case, item) for item in summary_surfaces}) if summary_surfaces is not None else [name for name in selected if "/" not in name and name.lower().endswith((".md", ".markdown"))]
    if "Summary.md" not in summaries or any(name not in selected or not name.lower().endswith((".md", ".markdown")) for name in summaries):
        raise HandoffError("Summary surfaces must include Summary.md and be selected Markdown deliverables")
    with core.case_lock(case):
        _validated(case)
        path = core.safe_destination(case, PACKAGE_PATH)
        if path.exists() and not replace:
            raise HandoffError("Review package exists; use --replace only after deciding to invalidate old reviews")
        package = {
            "schema_version": 1,
            "created_utc": core.utc_now(),
            "author_id": author_id.strip(),
            "required_roles": sorted(ROLES),
            "review_requirements": REVIEW_REQUIREMENTS,
            "deliverables": selected,
            "summary_surfaces": summaries,
            **_state(case, selected),
            "boundary": "Frozen byte identity and declared review coverage only; not semantic truth, proven reviewer independence, exhaustive recovery or runtime acceptance.",
        }
        if path.exists():
            previous_hash = core.sha256_file(path)
            archive = core.safe_destination(case, "work/delivery-review/package-" + previous_hash + ".json")
            if not archive.exists():
                core._atomic_bytes(archive, path.read_bytes())
        core.write_json(path, package)
        return {"status": "prepared", "package": str(path), "package_sha256": core.sha256_file(path), "required_roles": sorted(ROLES), "finding_count": len(package["finding_ids"])}


def _package(case):
    path = core.safe_destination(case, PACKAGE_PATH)
    package = core.read_json(path)
    if not isinstance(package, dict) or package.get("schema_version") != 1 or not _text(package.get("author_id")) or not core._timestamp(package.get("created_utc")):
        raise HandoffError("Invalid review package metadata")
    if _strings(package.get("required_roles"), "required roles") != ROLES:
        raise HandoffError("Review package must require both reviewer roles")
    deliverables = _strings(package.get("deliverables"), "deliverables")
    if not {"Summary.md", "viewer.html"}.issubset(deliverables):
        raise HandoffError("Review package omits required deliverables")
    selected = sorted(_relative(case, item) for item in deliverables)
    if selected != sorted(deliverables):
        raise HandoffError("Review package deliverables are not canonical")
    summaries = _strings(package.get("summary_surfaces"), "summary surfaces")
    if "Summary.md" not in summaries or any(name not in selected or not name.lower().endswith((".md", ".markdown")) for name in summaries):
        raise HandoffError("Review package summary surfaces are invalid")
    current = _state(case, selected)
    for key, value in current.items():
        if package.get(key) != value:
            raise HandoffError("Review package is stale or incomplete: " + key)
    return package, core.sha256_file(path)


def _review(case, path, package, digest):
    review_path = core.check_path(path, must_exist=True) if Path(path).is_absolute() else core.safe_destination(case, path)
    review = core.read_json(review_path)
    if not isinstance(review, dict):
        raise HandoffError("Review must be an object")
    if review.get("package_sha256") != digest:
        raise HandoffError("Review is for a different package")
    if review.get("role") not in ROLES or not _text(review.get("reviewer_id")):
        raise HandoffError("Review role or identity is missing")
    if review["reviewer_id"].strip().casefold() == package["author_id"].strip().casefold():
        raise HandoffError("The author cannot act as an independent reviewer")
    if review.get("verdict") != "pass" or not _text(review.get("coverage_notes")):
        raise HandoffError("Review has no passing verdict or coverage explanation")
    if _strings(review.get("reviewed_finding_ids"), "reviewed findings") != set(package["finding_ids"]):
        raise HandoffError("Review does not reconcile every indexed finding")
    examined = _strings(review.get("evidence_ids"), "examined evidence")
    if not examined.issubset(package["evidence_ids"]) or (package["finding_ids"] and package["evidence_ids"] and not examined):
        raise HandoffError("Review examined-evidence references are missing or invalid")
    critical = _strings(review.get("critical_finding_ids"), "critical findings")
    if not critical.issubset(package["finding_ids"]) or not set(package["critical_floor_finding_ids"]).issubset(critical):
        raise HandoffError("Review critical findings omit the required floor or reference unknown findings")
    issues = review.get("issues")
    if not isinstance(issues, list):
        raise HandoffError("Review issues must be an array")
    issue_ids = set()
    for issue in issues:
        if not isinstance(issue, dict) or any(not _text(issue.get(key)) for key in ("id", "detail")):
            raise HandoffError("Review issue metadata is invalid")
        if issue["id"] in issue_ids:
            raise HandoffError("Duplicate review issue identity")
        issue_ids.add(issue["id"])
        if issue.get("severity") not in {"critical", "high", "medium", "low", "info"} or issue.get("status") not in {"open", "resolved", "accepted-limit"}:
            raise HandoffError("Review issue classification is invalid")
        blocking = issue.get("blocking", issue["severity"] in {"critical", "high"})
        if type(blocking) is not bool:
            raise HandoffError("Review issue blocking flag is invalid")
        if issue["status"] != "resolved" and (blocking or issue["severity"] in {"critical", "high"}):
            raise HandoffError("Review contains an unresolved blocking or high-impact issue")
    if review["role"] == "evidence":
        findings = core._array(case, "findings")
        needed = {eid for row in findings if row["id"] in critical for eid in row["evidence_ids"]}
        if not needed.issubset(examined):
            raise HandoffError("Evidence reviewer has not accounted for each critical finding's evidence")
    if review["role"] == "report":
        coverage = review.get("summary_coverage")
        if not isinstance(coverage, list):
            raise HandoffError("Report review needs summary coverage excerpts")
        required = {(fid, name) for fid in critical for name in package["summary_surfaces"]}
        found = set()
        for row in coverage:
            if not isinstance(row, dict):
                raise HandoffError("Invalid summary coverage record")
            pair = (row.get("finding_id"), row.get("deliverable"))
            if pair not in required or pair in found or not _text(row.get("excerpt")):
                raise HandoffError("Summary coverage is duplicate, out of scope or empty")
            text = core.safe_destination(case, pair[1]).read_text(encoding="utf-8-sig")
            if row["excerpt"] not in text:
                raise HandoffError("A summary coverage excerpt is absent from the frozen deliverable")
            found.add(pair)
        if found != required:
            raise HandoffError("Report review omits a critical finding from a summary deliverable")
    return review


def check(case, reviews):
    case = core.check_path(case, must_exist=True)
    if len(reviews) != 2:
        raise HandoffError("Exactly two separate review records are required")
    with core.case_lock(case):
        validation = _validated(case)
        package, digest = _package(case)
        records = [_review(case, path, package, digest) for path in reviews]
        if {row["role"] for row in records} != ROLES:
            raise HandoffError("Both evidence and report reviewer roles are required")
        if len({row["reviewer_id"].strip().casefold() for row in records}) != 2:
            raise HandoffError("Reviewers must declare separate identities")
        if set(records[0]["critical_finding_ids"]) != set(records[1]["critical_finding_ids"]):
            raise HandoffError("Reviewers have not reconciled their critical-finding nominations")
        return {"status": "reviewed-handoff", "valid": True, "package_sha256": digest, "case_status": core.load_case(case)["status"], "source_status": validation["source_status"], "reviewer_roles": sorted(ROLES), "finding_count": len(package["finding_ids"]), "critical_finding_count": len(records[0]["critical_finding_ids"]), "boundary": package["boundary"]}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    prepare_parser = sub.add_parser("prepare")
    prepare_parser.add_argument("--case", required=True, type=Path)
    prepare_parser.add_argument("--deliverable", action="append", required=True)
    prepare_parser.add_argument("--author-id", required=True)
    prepare_parser.add_argument("--replace", action="store_true")
    prepare_parser.add_argument("--summary-surface", action="append", help="Selected Markdown report needing every critical finding; defaults to selected root Markdown and must include Summary.md")
    check_parser = sub.add_parser("check", description="Read the exact review record fields in package.json review_requirements. Each record binds package_sha256 to one actual independent reviewer, all finding IDs and critical nominations; the report reviewer also supplies exact summary_coverage excerpts.")
    check_parser.add_argument("--case", required=True, type=Path)
    check_parser.add_argument("--review", action="append", required=True, type=Path, help="Absolute review JSON path or a safe case-relative path; repeat for evidence and report reviewers")
    args = parser.parse_args(argv)
    try:
        result = prepare(args.case, args.deliverable, args.author_id, args.replace, args.summary_surface) if args.command == "prepare" else check(args.case, args.review)
    except (OSError, ValueError, TypeError, KeyError) as error:
        # Deliberately do not print malformed documents, excerpts, values or paths.
        message = str(error) if isinstance(error, HandoffError) else "Review input or filesystem error (" + type(error).__name__ + ")"
        print(json.dumps({"status": "blocked-handoff", "valid": False, "error": message}), file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
