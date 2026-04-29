#!/usr/bin/env python3
"""
Check AWS Bedrock costs against a configured threshold using Cost Explorer.

Usage:
    python check_costs.py --threshold 50 [--days 30] [--region us-east-1] [--output report.md]

Exit codes:
  0  Cost within threshold
  1  Cost exceeds threshold
  2  Script error
"""

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path


def get_bedrock_costs(days: int, region: str) -> dict:
    import boto3

    ce = boto3.client("ce", region_name="us-east-1")  # Cost Explorer is global, always us-east-1

    end   = datetime.now(timezone.utc).date()
    start = end - timedelta(days=days)

    response = ce.get_cost_and_usage(
        TimePeriod={"Start": start.isoformat(), "End": end.isoformat()},
        Granularity="MONTHLY",
        Filter={
            "Dimensions": {
                "Key":    "SERVICE",
                "Values": ["Amazon Bedrock"],
            }
        },
        GroupBy=[{"Type": "DIMENSION", "Key": "USAGE_TYPE"}],
        Metrics=["UnblendedCost"],
    )

    total_cost = 0.0
    breakdown  = []

    for result in response["ResultsByTime"]:
        period_start = result["TimePeriod"]["Start"]
        period_end   = result["TimePeriod"]["End"]
        for group in result.get("Groups", []):
            usage_type = group["Keys"][0]
            amount     = float(group["Metrics"]["UnblendedCost"]["Amount"])
            unit       = group["Metrics"]["UnblendedCost"]["Unit"]
            if amount > 0:
                breakdown.append({
                    "period":     f"{period_start} → {period_end}",
                    "usage_type": usage_type,
                    "cost":       amount,
                    "unit":       unit,
                })
                total_cost += amount

    return {
        "total_cost":  total_cost,
        "currency":    "USD",
        "period_days": days,
        "start":       start.isoformat(),
        "end":         end.isoformat(),
        "breakdown":   sorted(breakdown, key=lambda x: x["cost"], reverse=True),
    }


def build_report(costs: dict, threshold: float) -> str:
    total     = costs["total_cost"]
    exceeded  = total > threshold
    pct       = (total / threshold * 100) if threshold > 0 else 0
    status    = "🔴 THRESHOLD EXCEEDED" if exceeded else "🟢 WITHIN THRESHOLD"

    lines = [
        f"# Bedrock Cost Governance Report",
        f"",
        f"**Period:** {costs['start']} → {costs['end']} ({costs['period_days']} days)  ",
        f"**Generated:** {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}  ",
        f"**Status:** {status}",
        f"",
        f"## Cost Summary",
        f"",
        f"| Metric | Value |",
        f"|--------|-------|",
        f"| Total Bedrock spend | ${total:.4f} {costs['currency']} |",
        f"| Threshold | ${threshold:.2f} {costs['currency']} |",
        f"| Utilisation | {pct:.1f}% of threshold |",
        f"",
    ]

    if costs["breakdown"]:
        lines += [
            f"## Breakdown by Usage Type",
            f"",
            f"| Usage Type | Cost |",
            f"|-----------|------|",
        ]
        for item in costs["breakdown"]:
            lines.append(f"| {item['usage_type']} | ${item['cost']:.4f} |")
    else:
        lines.append("_No Bedrock usage found in this period._")

    if exceeded:
        lines += [
            f"",
            f"## ⚠️  Action Required",
            f"",
            f"Bedrock spend of **${total:.4f}** has exceeded the configured threshold of **${threshold:.2f}**.",
            f"",
            f"Recommended actions:",
            f"- Review the usage breakdown above for unexpected consumers",
            f"- Check API Gateway throttle limits on all Bedrock-connected endpoints",
            f"- Review model selection — consider Haiku over Sonnet/Opus for high-volume workloads",
            f"- Set up AWS Budgets alerts for ongoing monitoring",
        ]

    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="Check AWS Bedrock costs against a threshold.")
    parser.add_argument("--threshold", type=float, required=True, help="Monthly cost threshold in USD")
    parser.add_argument("--days",      type=int,   default=30,    help="Number of days to look back (default: 30)")
    parser.add_argument("--region",    default="us-east-1",       help="AWS region (default: us-east-1)")
    parser.add_argument("--output",    help="Write Markdown report to this file")
    parser.add_argument("--json-output", help="Write JSON cost data to this file")
    args = parser.parse_args()

    try:
        costs = get_bedrock_costs(args.days, args.region)
    except Exception as e:
        print(f"Error querying Cost Explorer: {e}", file=sys.stderr)
        sys.exit(2)

    report = build_report(costs, args.threshold)
    print(report)

    if args.output:
        Path(args.output).write_text(report)
        print(f"\nReport written to {args.output}", file=sys.stderr)

    if args.json_output:
        Path(args.json_output).write_text(json.dumps(costs, indent=2))

    sys.exit(1 if costs["total_cost"] > args.threshold else 0)


if __name__ == "__main__":
    main()
