"""The bundled pack: integrity, licensing and the boundary of what it may contain."""
from ai_governance_controls.content_pack import content_pack, resolve_kit_artifact, verify_pack
from ai_governance_controls.release_a import governance_get, governance_search

# Only fields the site publishes in the Control Tracker download, plus links. Worked
# examples, implementation notes and maturity levels stay on the control pages.
ALLOWED_CONTROL_FIELDS = {
    "slug", "url", "domain", "domain_label", "title", "summary", "objective", "typical_owner",
    "implementation_effort", "applies_to_agents", "evidence_requirements", "related_regulations",
    "related_playbooks",
}
ALLOWED_ARTIFACT_FIELDS = {"name", "kind", "purpose", "template", "example", "acceptanceCriteria"}


def test_pack_matches_its_hash_and_is_cc_by():
    pack = content_pack()
    assert verify_pack()
    assert pack["manifest"]["license"]["id"] == "CC-BY-4.0"
    assert pack["manifest"]["counts"]["controls"] == len(pack["controls"]) >= 100
    assert pack["manifest"]["counts"]["kits"] == len(pack["kits"]) >= 40


def test_pack_holds_only_published_download_fields():
    pack = content_pack()
    assert set(pack) == {"manifest", "controls", "kits", "legal_rules"}
    for cid, c in pack["controls"].items():
        assert set(c) <= ALLOWED_CONTROL_FIELDS, (cid, set(c) - ALLOWED_CONTROL_FIELDS)
        assert c["url"].startswith("https://aigovernance.com/controls/")
    for slug, k in pack["kits"].items():
        for key, a in k["artifacts"].items():
            assert set(a) == ALLOWED_ARTIFACT_FIELDS, (slug, key)


def test_search_covers_the_whole_library_and_filters():
    hits = governance_search("prompt injection")["results"]
    assert any(h["id"] == "AGT-002" for h in hits)
    assert len(hits) <= 20
    agentic = governance_search("audit", domain="Agentic AI")["results"]
    assert agentic and all(h["type"] == "control" for h in agentic)
    assert all(content_pack()["controls"][h["id"]]["domain"] == "agentic_ai" for h in agentic)
    kits = governance_search("vendor due diligence", artifact_type="kit")["results"]
    assert kits and all(h["type"] == "kit" for h in kits)


def test_get_control_points_to_the_page_for_implementation_detail():
    got = governance_get("agt-019")
    assert got["id"] == "AGT-019" and got["type"] == "control"
    assert got["sections"]["evidence_requirements"]
    assert got["url"] in got["more"]
    assert "CC BY 4.0" in got["attribution"]


def test_get_kit_and_artifact_by_qualified_and_bare_id():
    kit = governance_get("governing-mcp-servers-and-agent-tools")
    assert kit["type"] == "kit" and any(a["id"].endswith("/mcp-intake") for a in kit["sections"]["artifacts"])
    art = governance_get("governing-mcp-servers-and-agent-tools/mcp-intake")
    assert art["type"] == "kit_artifact" and art["sections"]["template"] and art["sections"]["acceptanceCriteria"]
    assert resolve_kit_artifact("mcp-intake") is not None
