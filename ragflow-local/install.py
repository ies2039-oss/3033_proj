"""Apply the local dataframe tools to an upstream RAGFlow v1.0.0 source tree."""

import argparse
from pathlib import Path


def with_hook(path, anchor, hook):
    source = path.read_text()
    if source.count(anchor) != 1:
        raise SystemExit(f"RAGFlow v1.0.0 hook location not found in {path}")
    if hook in source:
        return source
    return source.replace(anchor, anchor + hook)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    args = parser.parse_args()
    component = args.source / "internal/agent/component"
    agent = component / "agent.go"
    service = args.source / "internal/service/agent.go"
    agent_source = with_hook(
        agent,
        "\ttools = append(tools, mcpTools...)\n",
        "\ttools = append(tools, burstingTools(ctx)...)\n",
    )
    budget_anchor = "\tmaxSteps := p.MaxRounds*2 + 1\n"
    budget_hook = (
        "\t// The editor defaults to one round and hides the budget for runtime tools.\n"
        "\tif burstingWorkflowEnabled(ctx) {\n"
        "\t\tmaxSteps = max(p.MaxRounds, 5)*2 + 1\n"
        "\t}\n"
    )
    if agent_source.count(budget_anchor) != 1:
        raise SystemExit(f"RAGFlow v1.0.0 tool budget location not found in {agent}")
    if budget_hook not in agent_source:
        agent_source = agent_source.replace(budget_anchor, budget_anchor + budget_hook)
    service_source = with_hook(
        service,
        "\tagentTenantID := canvasRow.EffectiveTenantID()\n",
        "\tif version == \"\" {\n"
        "\t\tctx = component.WithBurstingWorkflow(ctx, canvasID, userID, canvasRow.UserID)\n"
        "\t}\n",
    )
    for filename in ("bursting_tools.go", "bursting_tools_test.go"):
        (component / filename).write_text(Path(__file__).with_name(filename).read_text())
    agent.write_text(agent_source)
    service.write_text(service_source)


if __name__ == "__main__":
    main()
