#!/usr/bin/env python3
"""
Validate a Bedrock Guardrail configuration against a compliance policy.

Usage:
    python validate_guardrails.py --config <config.json> [--policy <policy.yml>] [--output <report.md>]

Config JSON format matches terraform-aws-bedrock-guardrails module variables:
{
  "name": "my-guardrail",
  "content_filters": [
    {"category": "HATE", "input_strength": "HIGH", "output_strength": "HIGH"},
    ...
  ],
  "pii_entities": [
    {"type": "EMAIL", "action": "ANONYMIZE"},
    ...
  ],
  "denied_topics": [...],
  "blocked_words": [...],
  "enable_profanity_filter": false
}

Exit codes:
  0  All required checks passed
  1  One or more required checks failed
  2  Script error
"""

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import yaml


STRENGTH_WEIGHTS = {"NONE": 0, "LOW": 1, "MEDIUM": 2, "HIGH": 3}

PASS  = "✅ PASS"
WARN  = "⚠️  WARN"
FAIL  = "❌ FAIL"


def load_config(path: str) -> dict:
    with open(path) as f:
        return json.load(f)


def load_policy(path: str) -> dict:
    with open(path) as f:
        return yaml.safe_load(f)


def strength_gte(actual: str, minimum: str) -> bool:
    return STRENGTH_WEIGHTS.get(actual, 0) >= STRENGTH_WEIGHTS.get(minimum, 0)


def validate_content_filters(config: dict, policy: dict) -> list[dict]:
    results = []
    config_filters = {f["category"]: f for f in config.get("content_filters", [])}

    for req in policy["content_filters"]["required"]:
        cat = req["category"]
        min_in  = req["min_input_strength"]
        min_out = req["min_output_strength"]

        if cat not in config_filters:
            results.append({
                "check":   f"Content filter: {cat}",
                "status":  FAIL,
                "detail":  f"Required category '{cat}' is not configured.",
                "required": True,
            })
            continue

        f = config_filters[cat]
        in_ok  = strength_gte(f.get("input_strength",  "NONE"), min_in)
        out_ok = strength_gte(f.get("output_strength", "NONE"), min_out)

        if in_ok and out_ok:
            results.append({
                "check":   f"Content filter: {cat}",
                "status":  PASS,
                "detail":  f"input={f['input_strength']} (≥{min_in}), output={f['output_strength']} (≥{min_out})",
                "required": True,
            })
        else:
            issues = []
            if not in_ok:
                issues.append(f"input={f.get('input_strength','NONE')} (need ≥{min_in})")
            if not out_ok:
                issues.append(f"output={f.get('output_strength','NONE')} (need ≥{min_out})")
            results.append({
                "check":   f"Content filter: {cat}",
                "status":  FAIL,
                "detail":  "Strength too low: " + ", ".join(issues),
                "required": True,
            })

    for rec in policy["content_filters"].get("recommended", []):
        cat = rec["category"]
        if cat not in config_filters:
            results.append({
                "check":   f"Content filter: {cat} (recommended)",
                "status":  WARN,
                "detail":  f"Recommended category '{cat}' is not configured.",
                "required": False,
            })
        else:
            f = config_filters[cat]
            results.append({
                "check":   f"Content filter: {cat} (recommended)",
                "status":  PASS,
                "detail":  f"input={f['input_strength']}, output={f['output_strength']}",
                "required": False,
            })

    return results


def validate_pii(config: dict, policy: dict) -> list[dict]:
    results = []
    pii_entities = config.get("pii_entities", [])
    actions = {e["action"] for e in pii_entities}

    required_actions = policy["pii_entities"].get("required_actions", [])
    for action in required_actions:
        if action in actions:
            results.append({
                "check":   f"PII: {action} action present",
                "status":  PASS,
                "detail":  f"At least one PII entity uses action={action}.",
                "required": True,
            })
        else:
            results.append({
                "check":   f"PII: {action} action present",
                "status":  FAIL,
                "detail":  f"No PII entity with action={action} found. Configure at least one.",
                "required": True,
            })

    if not pii_entities:
        results.append({
            "check":   "PII: entities configured",
            "status":  WARN,
            "detail":  "No PII entity detection configured. Recommended for production.",
            "required": False,
        })

    for rec in policy["pii_entities"].get("recommended", []):
        match = next((e for e in pii_entities if e["type"] == rec["type"]), None)
        if match:
            results.append({
                "check":   f"PII: {rec['type']} (recommended)",
                "status":  PASS,
                "detail":  f"action={match['action']}",
                "required": False,
            })
        else:
            results.append({
                "check":   f"PII: {rec['type']} (recommended)",
                "status":  WARN,
                "detail":  f"Recommended PII type '{rec['type']}' not configured.",
                "required": False,
            })

    return results


def validate(config: dict, policy: dict) -> list[dict]:
    return validate_content_filters(config, policy) + validate_pii(config, policy)


def build_report(config: dict, results: list[dict], policy_path: str) -> str:
    passed   = sum(1 for r in results if r["status"] == PASS)
    warnings = sum(1 for r in results if r["status"] == WARN)
    failed   = sum(1 for r in results if r["status"] == FAIL and r["required"])
    total    = len(results)
    compliant = failed == 0

    lines = [
        f"# Bedrock Guardrail Governance Report",
        f"",
        f"**Guardrail:** `{config.get('name', 'unknown')}`  ",
        f"**Policy:** `{policy_path}`  ",
        f"**Generated:** {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}  ",
        f"**Compliance:** {'🟢 COMPLIANT' if compliant else '🔴 NON-COMPLIANT'}",
        f"",
        f"## Summary",
        f"",
        f"| | Count |",
        f"|---|---|",
        f"| ✅ Passed | {passed} |",
        f"| ⚠️  Warnings | {warnings} |",
        f"| ❌ Failed (required) | {failed} |",
        f"| Total checks | {total} |",
        f"",
        f"## Check Results",
        f"",
        f"| Check | Status | Detail |",
        f"|-------|--------|--------|",
    ]

    for r in results:
        lines.append(f"| {r['check']} | {r['status']} | {r['detail']} |")

    if not compliant:
        lines += [
            f"",
            f"## Required Actions",
            f"",
            f"The following required checks failed and must be resolved before deployment:",
            f"",
        ]
        for r in results:
            if r["status"] == FAIL and r["required"]:
                lines.append(f"- **{r['check']}**: {r['detail']}")

    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="Validate Bedrock Guardrail config against compliance policy.")
    parser.add_argument("--config",  required=True, help="Path to guardrail config JSON")
    parser.add_argument("--policy",  default=str(Path(__file__).parent.parent / "policies" / "guardrail_requirements.yml"),
                        help="Path to policy YAML")
    parser.add_argument("--output",  help="Write Markdown report to this file")
    parser.add_argument("--json-output", help="Write JSON results to this file")
    args = parser.parse_args()

    try:
        config = load_config(args.config)
        policy = load_policy(args.policy)
    except Exception as e:
        print(f"Error loading files: {e}", file=sys.stderr)
        sys.exit(2)

    results = validate(config, policy)
    report  = build_report(config, results, args.policy)

    print(report)

    if args.output:
        Path(args.output).write_text(report)
        print(f"\nReport written to {args.output}", file=sys.stderr)

    if args.json_output:
        Path(args.json_output).write_text(json.dumps(results, indent=2))

    failed = sum(1 for r in results if r["status"] == FAIL and r["required"])
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
