# AgentOps Eval Framework

AI evaluation framework for measuring agent quality, accuracy, and performance.

## Features
- Golden-set generation from production audit logs
- A/B comparison between model versions
- Regression detection with statistical significance testing
- Cost-aware evaluation (accuracy per dollar)
- Domain-specific metrics (finance accuracy, compliance pass rate)

## Usage

```python
from agentops_eval import EvalRunner, GoldenSet

golden = GoldenSet.from_audit_log("path/to/audit.jsonl")
runner = EvalRunner(model_a="sonnet", model_b="fine-tuned-v2")
results = runner.compare(golden, metrics=["accuracy", "cost", "latency"])
print(results.summary())
```

## Installation

```bash
pip install agentops-eval-framework
```

## License
Apache 2.0
