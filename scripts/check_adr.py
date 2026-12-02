#!/usr/bin/env python3
"""Zero-dependency structural checker for Architecture Decision Records (ADRs).

Inspired by babarot/regomark (https://zenn.dev/babarot/articles/regomark-adr-checker)
but reimplemented with the Python standard library only -- no Go, OPA, or rego.

Scope: this checks the *structure* of ADRs (sections, Status value, numbering,
supersede references, broken relative links). Semantic checks ("is this Decision
section turning into a spec?") are intentionally NOT here -- see .claude/rules/adr.md.

Exit codes:
  0  no violations (warnings may still be printed)
  1  at least one deny-level violation
  2  configuration / IO error (could not run the check)

Usage:
  python3 scripts/check_adr.py                      # check docs/adr
  python3 scripts/check_adr.py --dir path/to/adr    # check another directory
  python3 scripts/check_adr.py --format github      # GitHub Actions annotations
  python3 scripts/check_adr.py --config adr.config.json
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import sys
from dataclasses import dataclass, field

# --------------------------------------------------------------------------- #
# Configuration (overridable via adr.config.json or CLI).                      #
# Edit these defaults to adapt the kit to your repo's conventions.             #
# --------------------------------------------------------------------------- #

DEFAULTS = {
    # Directory that holds the ADR files, relative to the repo root.
    "dir": "docs/adr",
    # Filename pattern: 3-digit number, hyphen, lowercase-alphanumeric slug.
    "filename_regex": r"^(\d{3})-[a-z0-9]+(?:-[a-z0-9]+)*\.md$",
    # Files to exclude from checking (glob, matched against the basename).
    "exclude": ["000-*.md"],
    # Required section headings, in this exact order.
    "required_sections": ["Status", "Context", "Decision", "Consequences"],
    # Status values that stand alone (no reference needed).
    "status_values": ["Accepted", "Rejected", "Deprecated"],
    # Whether a gap in the numbering is a warning (True) or ignored (False).
    "warn_on_numbering_gap": True,
}

# Status lines that reference another ADR.
SUPERSEDED_RE = re.compile(r"^Superseded by ADR-(\d{3})$")
PARTLY_RE = re.compile(r"^Partly replaced by ADR-(\d{3})$")
# Markdown inline link:  [text](target)
LINK_RE = re.compile(r"\[[^\]]*\]\(([^)]+)\)")
# Headings
H1_RE = re.compile(r"^#\s+(.*\S)\s*$")
H2_RE = re.compile(r"^##\s+(.*\S)\s*$")
# H1 is expected to be "ADR-NNN: <title>"
H1_ADR_RE = re.compile(r"^ADR-(\d{3}):\s+\S")


@dataclass
class Finding:
    severity: str  # "deny" or "warn"
    path: str
    line: int
    rule: str
    message: str


@dataclass
class Adr:
    path: str  # repo-relative path, forward slashes
    abspath: str
    basename: str
    number: int | None
    lines: list[str]
    h1: tuple[int, str] | None = None  # (line_no, text)
    sections: list[tuple[int, str]] = field(default_factory=list)  # (line_no, name)
    status_value_line: tuple[int, str] | None = None
    supersedes_to: int | None = None  # ADR number this one is superseded by
    partly_to: list[int] = field(default_factory=list)


def load_config(explicit_path: str | None) -> dict:
    cfg = dict(DEFAULTS)
    path = explicit_path or "adr.config.json"
    if os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8") as fh:
                user = json.load(fh)
        except (OSError, json.JSONDecodeError) as exc:
            raise SystemExit(f"error: cannot read config {path}: {exc}")
        if not isinstance(user, dict):
            raise SystemExit(f"error: config {path} must be a JSON object")
        cfg.update(user)
    elif explicit_path:
        raise SystemExit(f"error: config file not found: {explicit_path}")
    return cfg


def is_excluded(basename: str, patterns: list[str]) -> bool:
    return any(fnmatch.fnmatch(basename, pat) for pat in patterns)


def parse_adr(abspath: str, repo_root: str, filename_re: re.Pattern) -> Adr:
    rel = os.path.relpath(abspath, repo_root).replace(os.sep, "/")
    basename = os.path.basename(abspath)
    with open(abspath, "r", encoding="utf-8") as fh:
        text = fh.read()
    lines = text.splitlines()

    m = filename_re.match(basename)
    number = int(m.group(1)) if m else None

    adr = Adr(path=rel, abspath=abspath, basename=basename, number=number, lines=lines)

    in_code = False
    for i, raw in enumerate(lines, start=1):
        stripped = raw.strip()
        if stripped.startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            continue
        if adr.h1 is None:
            hm = H1_RE.match(raw)
            if hm:
                adr.h1 = (i, hm.group(1))
                continue
        hm2 = H2_RE.match(raw)
        if hm2:
            adr.sections.append((i, hm2.group(1).strip()))

    _parse_status(adr)
    return adr


def _parse_status(adr: Adr) -> None:
    """Find the Status section and read its first non-empty line + supersede refs."""
    status_start = None
    status_end = len(adr.lines)
    for idx, (ln, name) in enumerate(adr.sections):
        if name == "Status":
            status_start = ln  # 1-based line of the heading
            if idx + 1 < len(adr.sections):
                status_end = adr.sections[idx + 1][0] - 1
            break
    if status_start is None:
        return
    first_set = False
    for ln in range(status_start, status_end):  # lines after the heading
        if ln >= len(adr.lines):
            break
        text = adr.lines[
            ln
        ].strip()  # adr.lines is 0-based; ln is heading's 1-based -> body starts here
        if not text or text.startswith("<!--") or text.startswith("-->"):
            continue
        if not first_set:
            adr.status_value_line = (ln + 1, text)
            first_set = True
        sm = SUPERSEDED_RE.match(text)
        if sm:
            adr.supersedes_to = int(sm.group(1))
        pm = PARTLY_RE.match(text)
        if pm:
            adr.partly_to.append(int(pm.group(1)))


def check(adrs: list[Adr], cfg: dict, repo_root: str) -> list[Finding]:
    findings: list[Finding] = []
    filename_re = re.compile(cfg["filename_regex"])
    by_number: dict[int, list[Adr]] = {}

    for adr in adrs:
        # --- filename-format ---
        if not filename_re.match(adr.basename):
            findings.append(
                Finding(
                    "deny",
                    adr.path,
                    1,
                    "filename-format",
                    f'filename "{adr.basename}" does not match {cfg["filename_regex"]}',
                )
            )
        if adr.number is not None:
            by_number.setdefault(adr.number, []).append(adr)

        _check_h1(adr, findings)
        _check_sections(adr, cfg, findings)
        _check_status(adr, cfg, findings)
        _check_links(adr, repo_root, findings)

    _check_numbering(by_number, adrs, cfg, findings)
    _check_supersede_refs(adrs, by_number, findings)
    _check_supersede_cycles(adrs, by_number, findings)
    return findings


def _check_h1(adr: Adr, findings: list[Finding]) -> None:
    if adr.h1 is None:
        findings.append(
            Finding(
                "deny", adr.path, 1, "h1-present", "missing H1 title (# ADR-NNN: ...)"
            )
        )
        return
    line_no, text = adr.h1
    hm = H1_ADR_RE.match(text)
    if not hm:
        findings.append(
            Finding(
                "deny",
                adr.path,
                line_no,
                "h1-format",
                f'H1 "{text}" must look like "ADR-NNN: <title>"',
            )
        )
        return
    if adr.number is not None and int(hm.group(1)) != adr.number:
        findings.append(
            Finding(
                "deny",
                adr.path,
                line_no,
                "h1-number-match",
                f"H1 number ADR-{hm.group(1)} does not match filename number {adr.number:03d}",
            )
        )


def _check_sections(adr: Adr, cfg: dict, findings: list[Finding]) -> None:
    required = cfg["required_sections"]
    present = [name for _, name in adr.sections]
    # presence
    for name in required:
        if name not in present:
            findings.append(
                Finding(
                    "deny", adr.path, 1, "required-sections", f'missing "## {name}"'
                )
            )
    # order: the required sections, in the order they appear, must match `required`
    seen_required = [name for name in present if name in required]
    # de-duplicate while keeping first occurrence for order comparison
    ordered_unique = list(dict.fromkeys(seen_required))
    expected_order = [name for name in required if name in ordered_unique]
    if ordered_unique != expected_order:
        findings.append(
            Finding(
                "deny",
                adr.path,
                1,
                "section-order",
                f"sections out of order: found {ordered_unique}, expected {expected_order}",
            )
        )


def _check_status(adr: Adr, cfg: dict, findings: list[Finding]) -> None:
    if not any(name == "Status" for _, name in adr.sections):
        return  # already reported by required-sections
    if adr.status_value_line is None:
        heading_line = next((ln for ln, name in adr.sections if name == "Status"), 1)
        findings.append(
            Finding(
                "deny",
                adr.path,
                heading_line,
                "status-value",
                "Status section is empty",
            )
        )
        return
    line_no, value = adr.status_value_line
    allowed_standalone = set(cfg["status_values"])
    if value in allowed_standalone:
        return
    if SUPERSEDED_RE.match(value) or PARTLY_RE.match(value):
        return
    findings.append(
        Finding(
            "deny",
            adr.path,
            line_no,
            "status-value",
            f'Status "{value}" is not one of {sorted(allowed_standalone)} '
            f'or "Superseded by ADR-NNN"',
        )
    )


def _check_links(adr: Adr, repo_root: str, findings: list[Finding]) -> None:
    # Only enforce broken relative links on ADRs that are "live" (Accepted).
    status = adr.status_value_line[1] if adr.status_value_line else ""
    if status != "Accepted":
        return
    adr_dir = os.path.dirname(adr.abspath)
    in_code = False
    for i, raw in enumerate(adr.lines, start=1):
        if raw.strip().startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            continue
        for target in LINK_RE.findall(raw):
            link = target.strip()
            # strip optional title:  (path "title")
            if " " in link and not link.startswith("<"):
                link = link.split(" ", 1)[0]
            link = link.strip("<>")
            if not link:
                continue
            low = link.lower()
            if low.startswith(("http://", "https://", "mailto:", "tel:", "#", "//")):
                continue
            if link.startswith("/"):
                resolved = os.path.normpath(
                    os.path.join(repo_root, link.lstrip("/").split("#", 1)[0])
                )
            else:
                resolved = os.path.normpath(
                    os.path.join(adr_dir, link.split("#", 1)[0])
                )
            if not os.path.exists(resolved):
                findings.append(
                    Finding(
                        "deny",
                        adr.path,
                        i,
                        "broken-link",
                        f'relative link target does not exist: "{link}"',
                    )
                )


def _check_numbering(by_number, adrs, cfg, findings) -> None:
    for num, group in by_number.items():
        if len(group) > 1:
            for adr in group:
                findings.append(
                    Finding(
                        "deny",
                        adr.path,
                        1,
                        "numbering-duplicate",
                        f"ADR number {num:03d} is used by {len(group)} files",
                    )
                )
    if cfg.get("warn_on_numbering_gap") and by_number:
        numbers = sorted(n for n in by_number if n > 0)
        if numbers:
            full = set(range(min(numbers), max(numbers) + 1))
            missing = sorted(full - set(numbers))
            for m in missing:
                findings.append(
                    Finding(
                        "warn",
                        cfg["dir"],
                        1,
                        "numbering-gap",
                        f"ADR number {m:03d} is missing between {min(numbers):03d} and {max(numbers):03d}",
                    )
                )


def _check_supersede_refs(adrs, by_number, findings) -> None:
    for adr in adrs:
        targets = []
        if adr.supersedes_to is not None:
            targets.append(("Superseded by", adr.supersedes_to))
        for t in adr.partly_to:
            targets.append(("Partly replaced by", t))
        for label, target in targets:
            line_no = adr.status_value_line[0] if adr.status_value_line else 1
            if target not in by_number:
                findings.append(
                    Finding(
                        "deny",
                        adr.path,
                        line_no,
                        "supersede-target-exists",
                        f"{label} ADR-{target:03d}, but no such ADR file exists",
                    )
                )
            elif adr.number is not None and target == adr.number:
                findings.append(
                    Finding(
                        "deny",
                        adr.path,
                        line_no,
                        "supersede-self",
                        f"ADR-{target:03d} cannot supersede itself",
                    )
                )


def _check_supersede_cycles(adrs, by_number, findings) -> None:
    graph: dict[int, int] = {}
    for adr in adrs:
        if adr.number is not None and adr.supersedes_to is not None:
            graph[adr.number] = adr.supersedes_to
    for start in list(graph):
        seen = set()
        node = start
        while node in graph:
            if node in seen:
                adr = by_number.get(start, [None])[0]
                if adr is not None:
                    line_no = adr.status_value_line[0] if adr.status_value_line else 1
                    findings.append(
                        Finding(
                            "deny",
                            adr.path,
                            line_no,
                            "supersede-cycle",
                            f"supersede chain starting at ADR-{start:03d} forms a cycle",
                        )
                    )
                break
            seen.add(node)
            node = graph[node]


def format_findings(findings: list[Finding], fmt: str) -> list[str]:
    out = []
    for f in findings:
        if fmt == "github":
            level = "error" if f.severity == "deny" else "warning"
            out.append(f"::{level} file={f.path},line={f.line}::[{f.rule}] {f.message}")
        else:  # text
            tag = "" if f.severity == "deny" else "warning: "
            out.append(f"{f.path}:{f.line}: {tag}[{f.rule}] {f.message}")
    return out


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(
        description="Structural checker for ADRs (dependency-free)."
    )
    ap.add_argument("--dir", help="ADR directory (overrides config)")
    ap.add_argument("--config", help="path to adr.config.json")
    ap.add_argument(
        "--root",
        default=".",
        help="repo root for resolving relative links (default: .)",
    )
    ap.add_argument("--format", choices=["text", "github"], default="text")
    args = ap.parse_args(argv)

    cfg = load_config(args.config)
    if args.dir:
        cfg["dir"] = args.dir

    repo_root = os.path.abspath(args.root)
    adr_dir = (
        os.path.join(repo_root, cfg["dir"])
        if not os.path.isabs(cfg["dir"])
        else cfg["dir"]
    )
    if not os.path.isdir(adr_dir):
        print(f"error: ADR directory not found: {adr_dir}", file=sys.stderr)
        return 2

    try:
        filename_re = re.compile(cfg["filename_regex"])
    except re.error as exc:
        print(f"error: bad filename_regex: {exc}", file=sys.stderr)
        return 2

    adrs: list[Adr] = []
    for name in sorted(os.listdir(adr_dir)):
        if not name.endswith(".md"):
            continue
        if is_excluded(name, cfg["exclude"]):
            continue
        adrs.append(parse_adr(os.path.join(adr_dir, name), repo_root, filename_re))

    if not adrs:
        print(f"no ADRs to check in {cfg['dir']} (excluding {cfg['exclude']})")
        return 0

    findings = check(adrs, cfg, repo_root)
    findings.sort(key=lambda f: (f.path, f.line, f.rule))

    for line in format_findings(findings, args.format):
        print(line)

    denies = sum(1 for f in findings if f.severity == "deny")
    warns = sum(1 for f in findings if f.severity == "warn")
    if args.format != "github":
        print(f"\nchecked {len(adrs)} ADR(s): {denies} error(s), {warns} warning(s)")
    return 1 if denies else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
