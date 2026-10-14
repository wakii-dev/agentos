# AgentOps Open Source Toolkit

Selected components from the AgentOps platform released under Apache 2.0 license for community adoption.

## Sub-packages

### eval-framework/
AI evaluation framework for measuring agent quality, accuracy, and performance. Includes golden-set generation, A/B comparison, and regression detection.

### mcp-tool-protocol/
Model Context Protocol (MCP) tool schema and reference implementation. Defines how AI agents discover, invoke, and compose tools in a standardized way.

### casan-assess-cli/
CASAN (Comprehensive AI System Assessment for Native operations) CLI tool. Scores a codebase against 8 maturity axes using artifact-based indicators.

## Quick Start

```bash
# Install a sub-package
pip install agentops-eval-framework
# or
pip install agentops-casan-cli
```

## Contributing

See [CONTRIBUTING.md](./CONTRIBUTING.md) for guidelines.

## License

Apache License 2.0. See [LICENSE](./LICENSE).
