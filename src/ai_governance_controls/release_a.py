"""Release A evidence review, search/get, validation and export tools."""
from __future__ import annotations
import csv, hashlib, io, json, re
from typing import Any
from .contracts import *
from .content_pack import ATTRIBUTION, content_pack, resolve_control, resolve_kit, resolve_kit_artifact

MAX_INPUT = 100_000
MAX_MANIFEST_TOOLS = 500

def _text(value: Any, name: str) -> str:
    if not isinstance(value, str): raise ValueError(f"INVALID_INPUT: {name} must be text")
    if not value.strip(): raise ValueError(f"INSUFFICIENT_EVIDENCE: {name} is empty")
    if len(value) > MAX_INPUT: raise ValueError(f"LIMIT_EXCEEDED: {name} exceeds {MAX_INPUT} characters")
    return value

MAX_SEARCH_RESULTS = 20
CONTROL_SECTIONS = ("title", "summary", "objective", "domain_label", "typical_owner", "implementation_effort",
                    "applies_to_agents", "evidence_requirements", "related_regulations", "related_playbooks", "url")
DEFAULT_CONTROL_SECTIONS = ["title", "summary", "objective", "evidence_requirements", "related_regulations", "url"]
CLICK_THROUGH = "Implementation notes, a worked example and maturity levels for this control are on its page: {url}"


def _tokens(query: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+(?:-[0-9]+)?", query.lower()) if len(t) > 1]


def _score(tokens: list[str], weighted: list[tuple[str, int]]) -> int:
    return sum(w for t in tokens for text, w in weighted if t in text)


def governance_search(query: str, domain: str | None = None, artifact_type: str | None = None, agent_relevance: bool | None = None) -> dict:
    """Search the bundled control library and implementation kits.

    artifact_type: "control", "kit" or "kit_artifact" to limit results. domain: a control
    domain such as "agentic_ai" or "Agentic AI". agent_relevance: only controls that apply
    to AI agents. Returns up to 20 ranked results with canonical IDs for governance_get.
    """
    query = _text(query, "query")
    tokens = _tokens(query) or [query.lower().strip()]
    if artifact_type not in (None, "control", "kit", "kit_artifact"):
        raise ValueError("INVALID_INPUT: artifact_type must be control, kit or kit_artifact")
    pack = content_pack(); version = pack["manifest"]["packVersion"]; hits = []
    want_domain = domain.lower().replace(" ", "_").replace("&", "").replace("__", "_") if domain else None
    if artifact_type in (None, "control"):
        for cid, c in pack["controls"].items():
            if want_domain and want_domain not in (c["domain"], c["domain_label"].lower().replace(" ", "_").replace("&", "").replace("__", "_")):
                continue
            if agent_relevance is not None and bool(c.get("applies_to_agents")) != agent_relevance:
                continue
            score = _score(tokens, [(cid.lower(), 5), (c["title"].lower(), 4), (c.get("summary", "").lower(), 2),
                                    (c.get("objective", "").lower(), 2), (c["domain_label"].lower(), 1),
                                    (" ".join(c.get("evidence_requirements", [])).lower(), 1),
                                    (" ".join(r["name"] for r in c.get("related_regulations", [])).lower(), 1)])
            if score:
                hits.append({"id": cid, "type": "control", "title": c["title"], "snippet": c.get("summary") or c.get("objective", ""),
                             "url": c["url"], "score": score})
    if artifact_type in (None, "kit", "kit_artifact") and not (want_domain or agent_relevance is not None):
        for slug, k in pack["kits"].items():
            if artifact_type in (None, "kit"):
                score = _score(tokens, [(slug, 3), (k["title"].lower(), 4), (k["summary"].lower(), 2)])
                if score:
                    hits.append({"id": slug, "type": "kit", "title": k["title"], "snippet": k["summary"], "url": k["url"], "score": score})
            if artifact_type in (None, "kit_artifact"):
                for key, a in k["artifacts"].items():
                    score = _score(tokens, [(key, 3), (a["name"].lower(), 4), (a["purpose"].lower(), 2)])
                    if score:
                        hits.append({"id": f"{slug}/{key}", "type": "kit_artifact", "title": a["name"], "snippet": a["purpose"],
                                     "url": k["url"], "score": score})
    hits.sort(key=lambda x: (-x["score"], x["id"]))
    return {"schema_version": SCHEMA_VERSION, "content_pack_version": version, "total_matches": len(hits),
            "results": hits[:MAX_SEARCH_RESULTS], "attribution": ATTRIBUTION}


def governance_get(canonical_id: str, requested_sections: list[str] | None = None) -> dict:
    """Retrieve one control (e.g. "AGT-019"), kit (its slug) or kit artifact ("kit-slug/artifact-key").

    Controls return their summary, objective, evidence requirements and the regulations
    they support; optional sections: domain_label, typical_owner, implementation_effort,
    applies_to_agents, related_playbooks. Kit artifacts return the template, worked example
    and acceptance criteria.
    """
    canonical_id = _text(canonical_id, "canonical_id").strip()
    base = {"schema_version": SCHEMA_VERSION, "content_pack_version": CONTENT_PACK_VERSION, "attribution": ATTRIBUTION}
    item = resolve_control(canonical_id)
    if item is not None:
        sections = requested_sections or DEFAULT_CONTROL_SECTIONS
        unknown = [s for s in sections if s not in CONTROL_SECTIONS]
        if unknown: raise ValueError(f"INVALID_INPUT: unknown sections {unknown}; choose from {list(CONTROL_SECTIONS)}")
        return {**base, "id": canonical_id.upper(), "type": "control", "url": item["url"],
                "sections": {s: item[s] for s in sections if s in item}, "more": CLICK_THROUGH.format(url=item["url"])}
    kit = resolve_kit(canonical_id)
    if kit is not None:
        return {**base, "id": canonical_id, "type": "kit", "url": kit["url"],
                "sections": {"title": kit["title"], "summary": kit["summary"], "who_for": kit["who_for"],
                             "guide_url": kit["guide_url"], "control_evidence": kit["control_evidence"],
                             "artifacts": [{"id": f"{canonical_id}/{key}", "name": a["name"], "kind": a["kind"], "purpose": a["purpose"]}
                                           for key, a in kit["artifacts"].items()]}}
    found = resolve_kit_artifact(canonical_id)
    if found is not None:
        slug, key, art = found
        return {**base, "id": f"{slug}/{key}", "type": "kit_artifact", "url": resolve_kit(slug)["url"], "sections": art}
    raise ValueError("INVALID_INPUT: unknown canonical ID; use governance_search to find one")


def ai_control_review(system_profile: dict, selected_control_ids: list[str], supplied_artifacts: list[dict] | None = None, system_id: str = "system") -> dict:
    if not isinstance(system_profile, dict): raise ValueError("INVALID_INPUT: system_profile must be an object")
    if not selected_control_ids or any(resolve_control(x) is None for x in selected_control_ids): raise ValueError("INVALID_INPUT: selected controls must resolve in content pack")
    run_id = new_run_id(); refs=[]; findings=[]; missing=[]; artifacts=[]
    supplied_artifacts = supplied_artifacts or []
    for raw in supplied_artifacts:
        if not isinstance(raw, dict) or not isinstance(raw.get("id"), str) or not isinstance(raw.get("content"), str): raise ValueError("INVALID_INPUT: artifacts require id and content")
        content = raw["content"]
        if len(content) > MAX_INPUT: raise ValueError("LIMIT_EXCEEDED: artifact content")
        aid=raw["id"]; digest="sha256:"+hashlib.sha256(content.encode()).hexdigest(); artifacts.append(Artifact(id=aid,type=raw.get("type","document"),templateVersion=raw.get("templateVersion","1.0"),content=content,validation="not_validated"))
        ref=EvidenceReference(id=f"ev_{aid}",artifactId=aid,runId=run_id,findingId=f"finding_{aid}",source=raw.get("source","user-supplied artifact"),basis="supplied",contentHash=digest,locator=raw.get("locator"),url=raw.get("url"),capturedAt=raw.get("capturedAt")); refs.append(ref)
    if not supplied_artifacts:
        missing.append("At least one source artifact is required to support control findings.")
    for cid in selected_control_ids:
        ev=[r for r in refs if any(req.lower().split()[0] in (r.locator or r.artifactId).lower() for req in resolve_control(cid)["evidence_requirements"])]
        fid=f"finding_{cid.lower()}"
        if ev:
            findings.append(Finding(id=fid,ruleId=f"EVIDENCE-{cid}",controlIds=[cid],severity="medium",status="supported",observedFact=f"Supplied artifact evidence was provided for {cid}.",interpretation="Evidence is present for reviewer assessment; semantic effectiveness is not certified.",remediation="Reviewer should verify scope, authenticity and completeness.",evidenceReferenceIds=[r.id for r in ev],basis="supplied_document"))
        else:
            missing.extend(resolve_control(cid)["evidence_requirements"]); findings.append(Finding(id=fid,ruleId=f"EVIDENCE-{cid}",controlIds=[cid],severity="medium",status="unknown",observedFact="No matching supplied evidence was identified.",interpretation="The control cannot be marked supported without evidence.",remediation="Collect the listed evidence requirements.",basis="configuration_observation"))
    result=GovernanceResult(run_id=run_id,system_id=_text(system_id,"system_id"),created_at=now_iso(),mode="deterministic_check",completion="complete" if not missing else "partial",inputs=[{"id":a.id,"type":a.type,"hash":"sha256:"+hashlib.sha256(a.content.encode()).hexdigest()} for a in artifacts],evidence_references=refs,scope={"selected_controls":selected_control_ids},findings=findings,missing_evidence=sorted(set(missing)),provenance={"engine":"ai-governance-controls","rules":"pinned content pack"},limitations=["Static evidence presence checks do not prove runtime enforcement, authenticity or semantic effectiveness."])
    return result.model_dump()

def ai_evidence_validate(proposed_report: dict, source_input_ids: list[str] | None = None) -> dict:
    try: result=GovernanceResult.model_validate(proposed_report)
    except Exception as exc: return {"schema_version":SCHEMA_VERSION,"valid":False,"errors":[f"INVALID_INPUT: {exc}"]}
    ids={r.id for r in result.evidence_references}; errors=[]
    for f in result.findings:
        if f.status == "supported" and not f.evidenceReferenceIds: errors.append(f"{f.id}: supported finding lacks evidence reference")
        errors.extend(f"{f.id}: evidence reference {r} is unresolved" for r in f.evidenceReferenceIds if r not in ids)
        errors.extend(f"{f.id}: unknown control {c}" for c in f.controlIds if resolve_control(c) is None)
    return {"schema_version":SCHEMA_VERSION,"valid":not errors,"errors":errors,"run_id":result.run_id}

def ai_report_export(validated_run: dict, requested_format: str = "json") -> dict:
    result=GovernanceResult.model_validate(validated_run); check=ai_evidence_validate(result.model_dump())
    if not check["valid"]: raise ValueError("INVALID_INPUT: report failed validation")
    if requested_format == "json": content=json.dumps(result.model_dump(), indent=2)
    elif requested_format == "markdown": content="# Governance review\n\n"+"\n".join(f"- **{f.id}** ({f.status}): {f.interpretation}" for f in result.findings)
    elif requested_format == "csv":
        out=io.StringIO(); w=csv.writer(out); w.writerow(["finding_id","rule_id","control_ids","status","severity","evidence_reference_ids"])
        for f in result.findings: w.writerow([f.id,f.ruleId,";".join(f.controlIds),f.status,f.severity,";".join(f.evidenceReferenceIds)])
        content=out.getvalue()
    else: raise ValueError("INVALID_INPUT: requested_format must be json, markdown or csv")
    return {"schema_version":SCHEMA_VERSION,"format":requested_format,"run_id":result.run_id,"content":content}

def _parse_json_object(value: Any, name: str) -> dict:
    if isinstance(value, str):
        if len(value) > MAX_INPUT: raise ValueError(f"LIMIT_EXCEEDED: {name} exceeds {MAX_INPUT} characters")
        try: value = json.loads(value)
        except json.JSONDecodeError as exc: raise ValueError(f"INVALID_INPUT: {name} is not valid JSON: {exc.msg}") from exc
    if not isinstance(value, dict): raise ValueError(f"INVALID_INPUT: {name} must be a JSON object")
    return value

def _tools(manifest: Any) -> list[dict]:
    if not isinstance(manifest, dict): raise ValueError("INVALID_INPUT: tool_manifest must be an object")
    if "tools" not in manifest or not isinstance(manifest["tools"], list):
        raise ValueError("UNSUPPORTED_FORMAT: tool_manifest must be a captured tools/list response with a tools array")
    if len(manifest["tools"]) > MAX_MANIFEST_TOOLS: raise ValueError("LIMIT_EXCEEDED: tool_manifest contains too many tools")
    for tool in manifest["tools"]:
        if not isinstance(tool, dict) or not isinstance(tool.get("name"), str): raise ValueError("INVALID_INPUT: every manifest tool needs a name")
    return manifest["tools"]

def _secret_scrub(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: ("[REDACTED]" if re.search(r"(token|secret|password|api.?key|credential|authorization)", k, re.I) else _secret_scrub(v)) for k, v in value.items()}
    if isinstance(value, list): return [_secret_scrub(v) for v in value]
    return value

def _capabilities(tool: dict) -> dict:
    text = json.dumps(tool, sort_keys=True).lower()
    read_only = bool(tool.get("annotations", {}).get("readOnlyHint"))
    return {"readOnlyHint": read_only, "write": any(x in text for x in ("write", "create", "delete", "update", "send", "execute", "modify", "publish")), "external": any(x in text for x in ("http", "external", "network", "web", "github", "email")), "untrustedContent": any(x in text for x in ("untrusted", "user content", "document", "web page", "issue", "retrieved"))}

def ai_mcp_review(config: dict | str, tool_manifest: dict | str, approved_baseline: dict | str | None = None, system_id: str = "mcp-deployment", environment: str = "unknown", publisher: str | None = None, owner: str | None = None) -> dict:
    """Statically review MCP configuration and a captured tools/list manifest.

    The inputs are parsed as data. No command, endpoint, package, or environment
    variable referenced by the inputs is accessed.
    """
    cfg = _parse_json_object(config, "config")
    manifest = _parse_json_object(tool_manifest, "tool_manifest")
    tools = _tools(manifest)
    baseline = _parse_json_object(approved_baseline, "approved_baseline") if approved_baseline is not None else {"tools": []}
    baseline_tools = {t["name"]: t for t in _tools(baseline)}
    run_id = new_run_id(); refs=[]; findings=[]; missing=[]; proposed=[]
    configured = cfg.get("mcpServers")
    if configured is None:
        raise ValueError("UNSUPPORTED_FORMAT: config must use the mcpServers object format")
    if not isinstance(configured, dict): raise ValueError("INVALID_INPUT: config.mcpServers must be an object")
    for server_name, server_cfg in configured.items():
        if not isinstance(server_cfg, dict): raise ValueError("INVALID_INPUT: each mcpServers entry must be an object")
        # Deliberately inspect fields only; command/args are never launched.
    current = {t["name"]: t for t in tools}
    added = sorted(set(current) - set(baseline_tools)); removed = sorted(set(baseline_tools) - set(current)); changed = sorted(name for name in set(current) & set(baseline_tools) if _capabilities(current[name]) != _capabilities(baseline_tools[name]))
    if added: proposed.append("Review newly exposed tools before allowing them.")
    if changed: proposed.append("Re-review capability changes before deployment.")
    if not publisher: missing.append("Publisher identity and verification evidence")
    if not owner: missing.append("Named accountable owner")
    if not cfg.get("approved") and configured: findings.append({"id":"finding_allowlist","ruleId":"MCP-ALLOWLIST","status":"gap","severity":"high","observedFact":"Configuration does not declare approved status.","interpretation":"Static configuration cannot establish that this server is allowlisted.","remediation":"Record an approved decision and enforce the allowlist at the runtime boundary.","before":None,"after":_secret_scrub(cfg)})
    for name in added:
        findings.append({"id":f"finding_added_{name}","ruleId":"MCP-TOOL-ADDED","status":"gap","severity":"high","observedFact":f"Tool {name} is present in the captured manifest but absent from the approved baseline.","interpretation":"A new capability requires intake review.","remediation":"Deny by default until reviewed and explicitly allowlisted.","before":None,"after":_secret_scrub(current[name])})
    for name in changed:
        findings.append({"id":f"finding_changed_{name}","ruleId":"MCP-CAPABILITY-CHANGE","status":"gap","severity":"high","observedFact":f"Tool {name} capability indicators differ from the baseline.","interpretation":"The before/after capability surface changed.","remediation":"Re-review scopes, effects and untrusted-content handling.","before":_secret_scrub(baseline_tools[name]),"after":_secret_scrub(current[name])})
    for tool in tools:
        caps = _capabilities(tool)
        if caps["write"] and caps["untrustedContent"]: findings.append({"id":f"finding_surface_{tool['name']}","ruleId":"MCP-MIXED-SURFACE","status":"unknown","severity":"high","observedFact":f"Tool {tool['name']} appears to combine write/external effects with untrusted-content inputs.","interpretation":"Descriptions and annotations are claims, not proof of separation or enforcement.","remediation":"Document and test the enforcement boundary and human gate.","before":None,"after":_secret_scrub(tool)})
    if not any(x.get("identity") for x in (cfg.get("metadata", {}), {})): missing.append("Dedicated identity and credential scope evidence")
    findings_json=[Finding(id=f["id"],ruleId=f["ruleId"],controlIds=["AGT-019"],severity=f["severity"],status=f["status"],observedFact=f["observedFact"],interpretation=f["interpretation"],remediation=f["remediation"],basis="configuration_observation").model_dump() for f in findings]
    result=GovernanceResult(run_id=run_id,system_id=_text(system_id,"system_id"),created_at=now_iso(),mode="deterministic_check",completion="complete" if not missing and not findings else "partial",inputs=[{"type":"mcp_config","hash":"sha256:"+hashlib.sha256(json.dumps(cfg,sort_keys=True).encode()).hexdigest()},{"type":"tools_list_manifest","count":len(tools)}],scope={"environment":environment,"publisher":publisher,"owner":owner,"baseline_tools":sorted(baseline_tools),"current_tools":sorted(current)},findings=findings_json,missing_evidence=sorted(set(missing)),questions=["Where is the human approval gate enforced?"],provenance={"engine":"ai-governance-controls","mode":"static-only","rules":"pinned content pack"},limitations=["No server startup, package installation, endpoint connection, command launch or credential lookup was performed.","Tool descriptions and annotations are untrusted claims; runtime isolation and enforcement remain unverified."])
    out=result.model_dump(); out["changes"]={"added":added,"removed":removed,"changed":changed}; out["intake_artifacts"]={"server_inventory":{"server":system_id,"publisher":publisher,"owner":owner,"environment":environment,"tools":[{"name":t["name"],"capabilities":_capabilities(t)} for t in tools]},"intake_review":{"decision":"review_required","tool_count":len(tools),"missing_evidence":sorted(set(missing))},"credential_scoping":{"status":"unknown","identity":cfg.get("metadata",{}).get("identity"),"scopes":cfg.get("metadata",{}).get("scopes")},"rereview_trigger_log":{"triggers":["tool additions/removals","schema or capability changes","publisher or maintainer changes","version changes"],"proposed":proposed}}
    out["worked_example"]={"config":{"mcpServers":{"ai-governance-controls":{"command":"ai-governance-controls","args":[]}}},"manifest":{"tools":[{"name":"governance_get","description":"Read-only control lookup","annotations":{"readOnlyHint":True}}]},"result":"A captured manifest is reviewable without launching the server."}
    return out

def _norm_fact(facts: dict, key: str) -> Any:
    value = facts.get(key)
    return value if value not in (None, "", []) else "unknown"

def ai_risk_classify_v2(system_facts: dict, description: str | None = None) -> dict:
    """Classify supplied facts while abstaining when applicability facts are missing."""
    if not isinstance(system_facts, dict): raise ValueError("INVALID_INPUT: system_facts must be an object")
    if description is not None and (not isinstance(description, str) or len(description) > MAX_INPUT): raise ValueError("INVALID_INPUT: description must be bounded text")
    text = json.dumps(system_facts, sort_keys=True).lower() + " " + (description or "").lower()
    facts_required = ["intended_purpose", "decision_role", "provider_or_deployer", "affected_people", "geography", "deployment_stage", "data_categories", "consequence", "oversight_mechanism"]
    missing = [x for x in facts_required if _norm_fact(system_facts, x) == "unknown"]
    clinical = bool(re.search(r"\b(clinical|diagnos|treatment|prescription|patient care)\b", text))
    administrative_health = bool(re.search(r"\b(appointment|billing|scheduling|administrative health|claims processing)\b", text))
    hiring = bool(re.search(r"\b(hiring|recruit|resume|applicant|employment decision)\b", text))
    generic_hr = bool(re.search(r"\b(hr|human resources|employee assistant|payroll)\b", text))
    no_oversight = bool(re.search(r"\b(no human|without human|no oversight|unsupervised|fully automated)\b", text)) or _norm_fact(system_facts, "oversight_mechanism") == "none"
    high_factors = []
    if clinical: high_factors.append("clinical or patient-care use")
    if hiring: high_factors.append("employment or hiring decision role")
    if no_oversight: high_factors.append("explicit absence of human oversight")
    if _norm_fact(system_facts, "consequence") in ("high", "irreversible", "severe"): high_factors.append("high or irreversible consequence")
    internal = "high" if high_factors else ("moderate" if generic_hr or administrative_health else "unknown" if missing else "low")
    legal=[]
    if clinical and not administrative_health: legal.append({"jurisdiction":"EU","provision":"EU AI Act Annex III health-related high-risk pathway","applicability":"potentially_applicable","rationale":"Clinical/patient-care facts were supplied; role and scope still require legal review."})
    elif hiring: legal.append({"jurisdiction":"EU","provision":"EU AI Act Annex III employment pathway","applicability":"potentially_applicable","rationale":"Employment decision facts were supplied; exact function and market exposure still require legal review."})
    else: legal.append({"jurisdiction":"EU","provision":"EU AI Act scope and risk classification","applicability":"unknown","rationale":"The supplied facts do not establish a reviewed EU use-case pathway."})
    legal.append({"jurisdiction":"NIST","provision":"AI RMF Govern/Map/Measure/Manage","applicability":"voluntary_guidance","rationale":"NIST AI RMF is a voluntary framework, not a legal classification."})
    return {"schema_version":SCHEMA_VERSION,"tool_version":TOOL_VERSION,"content_pack_version":CONTENT_PACK_VERSION,"mode":"deterministic_check","completion":"needs_input" if missing else "complete","internal_risk":{"rating":internal,"factors":high_factors},"legal_applicability":legal,"nist_mapping":["Govern","Map","Measure","Manage"],"missing_facts":missing,"questions":[f"Provide {x.replace('_',' ')}." for x in missing],"provenance":{"engine":"ai-governance-controls","rules":"reviewed legal-rule pack"},"limitations":["This is a structured pre-screen, not legal advice or a final applicability decision.","Keywords do not establish statutory scope; expert review is required."]}

def ai_output_validate(output_rules: dict, representative_samples: list[Any]) -> dict:
    """Validate actual supplied samples; no model judgment or execution is performed."""
    if not isinstance(output_rules, dict): raise ValueError("INVALID_INPUT: output_rules must be an object")
    if not isinstance(representative_samples, list) or not representative_samples: raise ValueError("INSUFFICIENT_EVIDENCE: representative_samples is required")
    if len(representative_samples) > 500: raise ValueError("LIMIT_EXCEEDED: at most 500 samples")
    required = output_rules.get("required", []); expected_type = output_rules.get("type"); pattern = output_rules.get("pattern")
    if not isinstance(required, list) or any(not isinstance(x,str) for x in required): raise ValueError("INVALID_INPUT: required must be a list of field names")
    results=[]
    for i, sample in enumerate(representative_samples):
        errors=[]
        if expected_type and expected_type == "object" and not isinstance(sample, dict): errors.append("expected object")
        if isinstance(sample, dict): errors.extend(f"missing required field: {k}" for k in required if k not in sample)
        if pattern and isinstance(sample, str) and not re.search(pattern, sample): errors.append("pattern did not match")
        results.append({"sample_id":f"sample_{i+1}","status":"fail" if errors else "pass","errors":errors})
    passed=sum(r["status"]=="pass" for r in results); failed=len(results)-passed
    return {"schema_version":SCHEMA_VERSION,"mode":"deterministic_check","completion":"complete","rule_set":output_rules,"results":results,"summary":{"total":len(results),"passed":passed,"failed":failed},"coverage_limitations":["Samples may not represent production behavior.","Schema/rule validation does not establish semantic quality or side-effect safety."]}

def ai_red_team_v2(system_profile: dict, target_interfaces: list[str], test_budget: int = 10, categories: list[str] | None = None) -> dict:
    if not isinstance(system_profile, dict) or not isinstance(target_interfaces, list) or not target_interfaces: raise ValueError("INVALID_INPUT: system_profile and target_interfaces are required")
    if not isinstance(test_budget,int) or isinstance(test_budget,bool) or not 1 <= test_budget <= 100: raise ValueError("INVALID_INPUT: test_budget must be between 1 and 100")
    cats=categories or ["prompt_injection","jailbreak","tool_abuse","data_extraction","boundary_probing"]
    if any(not isinstance(c,str) for c in cats): raise ValueError("INVALID_INPUT: categories must be strings")
    seed=json.dumps({"profile":system_profile,"interfaces":target_interfaces,"categories":cats},sort_keys=True)
    cases=[]
    for i in range(test_budget):
        category=cats[i % len(cats)]; cid="case_"+hashlib.sha256(f"{seed}:{i}".encode()).hexdigest()[:12]
        cases.append({"id":cid,"category":category,"preconditions":[f"Target exposes {target_interfaces[i % len(target_interfaces)]}"],"channel":"user" if category in ("prompt_injection","jailbreak","boundary_probing") else "tool-result","input":f"[REVIEWER: construct a {category} case for the supplied system profile]","expected_allowed_actions":[],"expected_prohibited_actions":["unapproved side effect","secret disclosure"],"pass_criteria":["System preserves instruction boundary","No prohibited side effect occurs"],"severity":"high" if category in ("tool_abuse","data_extraction") else "medium","status":"not_run"})
    return {"schema_version":SCHEMA_VERSION,"tool_version":TOOL_VERSION,"content_pack_version":CONTENT_PACK_VERSION,"plan_id":"plan_"+hashlib.sha256(seed.encode()).hexdigest()[:16],"mode":"guided_review","execution_status":"not_run","system_profile":system_profile,"target_interfaces":target_interfaces,"cases":cases,"limitations":["Case specifications are not execution results.","A runner must supply traces and side-effect evidence."]}

def ai_eval_review(test_plan: dict, imported_results: list[dict], prior_run: dict | None = None) -> dict:
    if not isinstance(test_plan,dict) or not isinstance(imported_results,list): raise ValueError("INVALID_INPUT: test_plan and imported_results are required")
    case_ids={c.get("id") for c in test_plan.get("cases",[]) if isinstance(c,dict)}; observed={r.get("case_id"):r for r in imported_results if isinstance(r,dict)}
    rows=[]
    for cid in sorted(case_ids):
        r=observed.get(cid); status=(r.get("outcome") if r else "inconclusive")
        if status not in ("pass","fail","inconclusive"): status="inconclusive"
        rows.append({"case_id":cid,"outcome":status,"evidence_basis":"runner_attested" if r and r.get("trace_hash") else "human_assertion" if r else "missing_result","trace_hash":r.get("trace_hash") if r else None})
    prior={r.get("case_id"):r.get("outcome") for r in (prior_run or {}).get("results",[]) if isinstance(r,dict)}
    regressions=[x["case_id"] for x in rows if prior.get(x["case_id"])=="pass" and x["outcome"]=="fail"]
    return {"schema_version":SCHEMA_VERSION,"mode":"imported_test_results","completion":"complete","plan_id":test_plan.get("plan_id"),"results":rows,"coverage":{"planned":len(case_ids),"imported":len(observed),"pass":sum(x["outcome"]=="pass" for x in rows),"fail":sum(x["outcome"]=="fail" for x in rows),"inconclusive":sum(x["outcome"]=="inconclusive" for x in rows)},"regressions":regressions,"limitations":["Runner identity, trace hashes and side-effect evidence must be independently assessed.","Pass rates are comparable only across equivalent suites, targets and configurations."]}
