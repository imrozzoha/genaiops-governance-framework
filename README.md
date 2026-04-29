# genaiops-governance-framework

Governance-as-Code for AWS Bedrock AI workloads. Validates guardrail configurations against compliance policy on every PR, enforces cost thresholds on a weekly schedule, and generates a combined governance report as a CI artifact — all via GitHub Actions.

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

---

## What it does

| Workflow | Trigger | What it enforces |
|----------|---------|-----------------|
| [guardrail-validate](.github/workflows/guardrail-validate.yml) | PR / push to `*.tf`, `*.tfvars`, `guardrail*.json` | Guardrail config meets minimum content filter and PII requirements |
| [cost-governance](.github/workflows/cost-governance.yml) | Weekly Monday 6am UTC | Bedrock spend ≤ configured USD threshold |
| [governance-report](.github/workflows/governance-report.yml) | Weekly Monday 7am UTC | Combined executive report — uploaded as 90-day artifact |

---

## Architecture

```
Pull Request (guardrail config change)
        │
        ▼
guardrail-validate.yml
  │
  ├── validate_guardrails.py
  │     ├── Loads guardrail config JSON
  │     ├── Loads policies/guardrail_requirements.yml
  │     ├── Checks: content filter categories present + strength ≥ minimum
  │     ├── Checks: PII entity actions configured
  │     └── Outputs: Markdown report + JSON results
  │
  ├── Posts compliance report as PR comment
  ├── Uploads report as GitHub Actions artifact
  └── Blocks merge if required checks fail


Weekly Schedule (Monday)
        │
        ├── cost-governance.yml
        │     ├── check_costs.py → AWS Cost Explorer API
        │     ├── Compares against BEDROCK_COST_THRESHOLD (repo variable)
        │     ├── Opens GitHub issue if threshold exceeded
        │     └── Uploads cost report artifact
        │
        └── governance-report.yml (runs after cost-governance)
              ├── validate_guardrails.py
              ├── check_costs.py
              ├── generate_report.py → combined Markdown report
              ├── Uploads to GitHub Actions (90-day retention)
              └── Writes to GitHub Actions job summary
```

---

## Quick start

### 1. Fork or use as a template

```bash
git clone https://github.com/imrozzoha/genaiops-governance-framework.git
cd genaiops-governance-framework
```

### 2. Configure repo variables and secrets

In your GitHub repo → Settings → Secrets and variables → Actions:

**Secrets:**
| Secret | Description |
|--------|-------------|
| `AWS_ROLE_ARN` | IAM role ARN for OIDC authentication (needs `ce:GetCostAndUsage`) |

**Variables:**
| Variable | Description | Default |
|----------|-------------|---------|
| `BEDROCK_COST_THRESHOLD` | Monthly cost threshold in USD | `50` |
| `AWS_REGION` | Your AWS region | `ap-southeast-2` |

### 3. Configure the compliance policy

Edit [`policies/guardrail_requirements.yml`](policies/guardrail_requirements.yml) to set your minimum requirements:

```yaml
content_filters:
  required:
    - category: HATE
      min_input_strength: HIGH
      min_output_strength: HIGH
    # ... add/remove categories as needed

pii_entities:
  required_actions:
    - ANONYMIZE  # at least one PII entity must use ANONYMIZE
```

### 4. Validate a guardrail config locally

```bash
pip install pyyaml

python scripts/validate_guardrails.py \
  --config examples/compliant.json \
  --policy policies/guardrail_requirements.yml
```

---

## Guardrail config format

Config JSON matches the [terraform-aws-bedrock-guardrails](https://github.com/imrozzoha/terraform-aws-bedrock-guardrails) module variable schema:

```json
{
  "name": "my-guardrail",
  "content_filters": [
    { "category": "HATE",       "input_strength": "HIGH", "output_strength": "HIGH" },
    { "category": "VIOLENCE",   "input_strength": "HIGH", "output_strength": "HIGH" },
    { "category": "SEXUAL",     "input_strength": "HIGH", "output_strength": "HIGH" },
    { "category": "MISCONDUCT", "input_strength": "HIGH", "output_strength": "HIGH" }
  ],
  "pii_entities": [
    { "type": "EMAIL", "action": "ANONYMIZE" },
    { "type": "PHONE", "action": "ANONYMIZE" }
  ]
}
```

See [examples/compliant.json](examples/compliant.json) and [examples/non-compliant.json](examples/non-compliant.json).

---

## Compliance policy reference

`policies/guardrail_requirements.yml` defines:

- **Required content filters** — categories that must be present with minimum strength levels
- **Recommended content filters** — categories that generate warnings if missing
- **Required PII actions** — at least one entity must use `ANONYMIZE` (not just `BLOCK`)
- **Recommended PII entities** — specific types that generate warnings if missing

Strength levels (ascending): `NONE` → `LOW` → `MEDIUM` → `HIGH`

---

## Scripts

| Script | Purpose |
|--------|---------|
| `scripts/validate_guardrails.py` | Validate guardrail JSON against policy YAML |
| `scripts/check_costs.py` | Query AWS Cost Explorer and compare against threshold |
| `scripts/generate_report.py` | Combine validation + cost results into executive report |

All scripts support `--help` and exit code `1` on failure (for CI integration).

---

## IAM requirements

The AWS role needs:

```json
{
  "Statement": [
    {
      "Effect": "Allow",
      "Action": ["ce:GetCostAndUsage"],
      "Resource": "*"
    }
  ]
}
```

Use OIDC for keyless authentication — see [AWS OIDC with GitHub Actions](https://docs.github.com/en/actions/deployment/security-hardening-your-deployments/configuring-openid-connect-in-amazon-web-services).

---

## Real-world usage

This framework governs the [Career Concierge](https://imrozzoha.com) AI agent — a production Bedrock deployment using Claude Haiku 4.5. The guardrail policy in this repo reflects the actual production requirements: HIGH content filtering across all harmful categories, PII anonymisation for email and phone, and a cost threshold aligned to portfolio traffic volumes.

---

## Related projects

- [terraform-aws-bedrock-guardrails](https://github.com/imrozzoha/terraform-aws-bedrock-guardrails) — Deploy the guardrails this framework validates
- [aws-bedrock-rag-pipeline](https://github.com/imrozzoha/aws-bedrock-rag-pipeline) — The RAG pipeline this framework governs
- [devsecops-pipeline-templates](https://github.com/imrozzoha/devsecops-pipeline-templates) — Reusable security scanning workflows

---

## License

MIT — see [LICENSE](LICENSE).

---

## Author

**Imrozzoha Chowdhury** — Senior Staff DevSecOps & Platform Engineer
[imrozzoha.com](https://imrozzoha.com) · [LinkedIn](https://linkedin.com/in/imrozzoha)
