# Sealed External Benchmark Datasets

All full benchmark corpora are stored strictly **outside** this repository and verified via SHA-256 manifest (`MANIFEST.json`, `manifest_sha256: d1cf35572d2c81abcadb015aee9badf3919826aa8f1e0c2ba6e745a21959ff69`) prior to benchmark execution so evaluation data cannot contaminate source code or training fixtures.

## Included Public Permissive Sources

| Dataset | Official Repository | License | Role in 3-Tier Evaluation |
| :--- | :--- | :--- | :--- |
| **JSON-Schema-Test-Suite** | https://github.com/json-schema-org/JSON-Schema-Test-Suite | MIT | **Tier 1**: 707 unified validation cases including earlier drafts covering `type`, `properties`, `required`, `additionalProperties`, numeric bounds, regex `pattern`, `enum`, `const`, `items`, `allOf`/`anyOf`/`oneOf`/`not`. |
| **SchemaStore Sample** | https://github.com/SchemaStore/schemastore | Apache-2.0 | **Tier 1**: 24 real-world production manifest checks across `package.json`, `tsconfig.json`, `pyproject.json`, `dependabot-2.0.json`, and `github-action.json`. |
| **JSONTestSuite** | https://github.com/nst/JSONTestSuite | MIT | **Tier 2**: 95 valid (`y_*.json`) and 188 malformed/non-RFC-8259 (`n_*.json`) payloads testing strict RFC-8259 admission and parser crash resilience. |
| **Programmatic OOD Secret & Decoy Suite** | Synthesized at runtime in `benchmarks/run_sealed_benchmarks.py` | MIT | **Tier 3**: 15 synthetic credential classes assembled programmatically at runtime (zero static token literals) vs 18 benign lookalike decoys (UUIDv4, SHA-256, ISO-8601, 11-digit order IDs, Bearer/Basic prose). |

## Reproducing Benchmarks Locally

Set `SEALED_DIR` to the original, outside-repository bundle. Its 1,560 entries and manifest digest are pinned. An arbitrary fresh clone or a regenerated manifest will fail verification. The runner checks the full inventory, sizes and SHA-256 before and after evaluation.

```powershell
$env:PYTHONPATH = "backend/src"
$env:PYTHONDONTWRITEBYTECODE = "1"
.venv/Scripts/python.exe -B benchmarks/run_sealed_benchmarks.py --sealed-dir "$env:SEALED_DIR"
```
