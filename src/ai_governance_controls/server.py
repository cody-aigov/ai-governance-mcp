import json

from mcp.server.fastmcp import FastMCP
from .content_pack import ATTRIBUTION, content_pack, resolve_control, resolve_kit
from .controls.saf_002 import ai_safety_screen
from .controls.hoc_001 import ai_risk_classify
from .controls.sec_005 import ai_red_team
from .release_a import governance_search, governance_get, ai_control_review, ai_evidence_validate, ai_report_export, ai_mcp_review, ai_risk_classify_v2, ai_output_validate, ai_red_team_v2, ai_eval_review

mcp = FastMCP(
    "AI Governance Controls",
    instructions=(
        "Governance checks plus a bundled, versioned copy of the AI Governance Institute control library "
        "and implementation kits. Use governance_search to find controls, kits and kit artifacts, then "
        "governance_get for the exact text. Cite the control or kit URL in answers; implementation notes "
        "and worked examples for each control are on its aigovernance.com page. " + ATTRIBUTION
    ),
)

mcp.tool()(ai_safety_screen)
mcp.tool()(ai_risk_classify)
mcp.tool()(ai_red_team)
mcp.tool()(governance_search)
mcp.tool()(governance_get)
mcp.tool()(ai_control_review)
mcp.tool()(ai_evidence_validate)
mcp.tool()(ai_report_export)
mcp.tool()(ai_mcp_review)
mcp.tool()(ai_risk_classify_v2)
mcp.tool()(ai_output_validate)
mcp.tool()(ai_red_team_v2)
mcp.tool()(ai_eval_review)


@mcp.resource("aigov://pack/manifest", mime_type="application/json")
def pack_manifest() -> str:
    """Version, counts, license and content hash of the bundled content pack."""
    return json.dumps(content_pack()["manifest"], indent=2)


@mcp.resource("aigov://controls", mime_type="application/json")
def control_index() -> str:
    """Every control's ID, title, domain and URL."""
    controls = content_pack()["controls"]
    return json.dumps([{"id": cid, "title": c["title"], "domain": c["domain_label"], "url": c["url"]}
                       for cid, c in controls.items()], indent=2)


@mcp.resource("aigov://controls/{control_id}", mime_type="application/json")
def control_resource(control_id: str) -> str:
    """One control from the bundled library."""
    item = resolve_control(control_id)
    if item is None:
        raise ValueError(f"Unknown control {control_id}")
    return json.dumps({"id": control_id.upper(), **item, "attribution": ATTRIBUTION}, indent=2)


@mcp.resource("aigov://kits/{slug}", mime_type="application/json")
def kit_resource(slug: str) -> str:
    """One implementation kit with its templates, worked examples and acceptance criteria."""
    kit = resolve_kit(slug)
    if kit is None:
        raise ValueError(f"Unknown kit {slug}")
    return json.dumps({"slug": slug, **kit, "attribution": ATTRIBUTION}, indent=2)


@mcp.prompt()
def agent_deployment_review(system_description: str) -> str:
    """Review an AI agent deployment against the agentic AI controls before it goes live."""
    return (
        "Review this AI agent deployment before it goes live.\n\n"
        f"Deployment:\n{system_description}\n\n"
        "1. Use governance_search with domain='agentic_ai' to find the controls that apply.\n"
        "2. For each relevant control, use governance_get and compare its evidence requirements with what the "
        "description shows. Mark each one supported, missing or unknown; never assume evidence that isn't described.\n"
        "3. If the agent uses MCP servers, suggest running ai_mcp_review on the captured configuration.\n"
        "4. List the missing evidence as next steps, citing each control's URL."
    )


@mcp.prompt()
def build_governance_artifact(need: str) -> str:
    """Find and fill in the implementation kit template that fits a governance need."""
    return (
        f"I need this governance artifact: {need}\n\n"
        "Use governance_search with artifact_type='kit_artifact' to find the best matching template, then "
        "governance_get to retrieve it. Show the template, explain each section briefly using the worked example, "
        "and finish with the acceptance criteria as a checklist. Cite the kit URL."
    )


def main():
    mcp.run()


if __name__ == "__main__":
    main()
