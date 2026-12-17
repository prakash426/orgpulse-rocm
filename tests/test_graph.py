import json
import sys
from pathlib import Path

import networkx as nx

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from orgpulse.graph import (  # noqa: E402
    build_dependency_graph,
    export_graph_json,
    extract_sobject_subgraph,
    graph_stats,
)
from orgpulse.parser import parse_sfdx_directory, run_static_rules  # noqa: E402
from orgpulse.parser.models import ParsedComponent  # noqa: E402

SYNTHETIC_ROOT = REPO_ROOT / "fixtures" / "synthetic_sfdx"
OSS_ROOT = REPO_ROOT / "fixtures" / "oss_dreamhouse"

OPP_HUB = "SObject:Opportunity"
ACCOUNT_HUB = "SObject:Account"
VALIDATION = "ValidationRule:Opportunity.Require_Approval_Before_Close"
AUTO_FLOW = "Flow:Opp_Auto_Approve_AfterSave"
SYNC_FLOW = "Flow:Opportunity_Sync_Flow"
OPP_TRIGGER = "Trigger:OpportunityTrigger"
OPP_HANDLER = "Apex:OpportunityTriggerHandler"
WORKFLOW = "WorkflowRule:Opportunity.Sync_On_Stage_Change"
DISCOUNT_FIELD = "Field:Opportunity.Discount_Approved__c"
SYNC_FIELD = "Field:Opportunity.Sync_Status__c"


def _synthetic_graph():
    components = parse_sfdx_directory(SYNTHETIC_ROOT)
    findings = run_static_rules(components)
    return build_dependency_graph(components, findings)


def _edge(graph, source, target):
    data = graph.get_edge_data(source, target)
    assert data is not None, f"missing edge {source} -> {target}"
    return data


def test_graph_invariants_and_node_attrs():
    graph = _synthetic_graph()
    stats = graph_stats(graph)
    print(f"synthetic_sfdx stats={stats}")
    assert stats["node_count"] == graph.number_of_nodes()
    assert stats["static_verified"] + stats["inferred"] == stats["edge_count"]
    for _, _, data in graph.edges(data=True):
        assert data["rel"]
        assert data["confidence"] in {"STATIC_VERIFIED", "INFERRED"}
        assert data["evidence"]
    hub = graph.nodes[OPP_HUB]
    assert hub["kind"] == "SObject" and hub["sobject"] == "Opportunity"
    handler = graph.nodes[OPP_HANDLER]
    assert handler["kind"] == "ApexClass"
    assert handler["finding_count"] == 2
    assert handler["max_severity"] == "CRITICAL"
    assert graph.nodes[AUTO_FLOW]["save_order_steps"] == [14]
    assert graph.nodes[OPP_HANDLER]["finding_count"] >= 0


def test_s1_validation_flow_share_discount_field_on_opportunity():
    graph = _synthetic_graph()
    undirected = graph.to_undirected()
    assert OPP_HUB in undirected[AUTO_FLOW]
    assert OPP_HUB in undirected[VALIDATION]
    reads = _edge(graph, VALIDATION, DISCOUNT_FIELD)
    assert reads["rel"] == "READS_FIELD" and reads["confidence"] == "STATIC_VERIFIED"
    writes = _edge(graph, AUTO_FLOW, DISCOUNT_FIELD)
    assert writes["rel"] == "UPDATES_FIELD" and writes["confidence"] == "STATIC_VERIFIED"
    interaction = _edge(graph, VALIDATION, AUTO_FLOW)
    assert interaction["rel"] == "SAVE_ORDER_INTERACTION"
    assert interaction["confidence"] == "STATIC_VERIFIED"
    assert "Discount_Approved__c" in interaction["evidence"]


def test_s2_multihop_flow_trigger_handler_account_path():
    graph = _synthetic_graph()
    undirected = graph.to_undirected()
    path = [SYNC_FLOW, OPP_HUB, OPP_TRIGGER, OPP_HANDLER, ACCOUNT_HUB]
    for source, target in zip(path, path[1:]):
        assert target in undirected[source], f"no undirected link {source} - {target}"
    assert nx.has_path(undirected, SYNC_FLOW, ACCOUNT_HUB)
    calls = _edge(graph, OPP_TRIGGER, OPP_HANDLER)
    assert calls["rel"] == "CALLS_APEX" and calls["confidence"] == "STATIC_VERIFIED"
    last = _edge(graph, OPP_HANDLER, ACCOUNT_HUB)
    assert last["confidence"] == "INFERRED"
    assert last["rel"] in {"INFERRED_DML_OR_QUERY", "DYNAMIC_APEX_REF"}


def test_s3_rollup_summarizes_child_and_cascades_parent_save():
    graph = _synthetic_graph()
    rollup_id = next(
        node_id
        for node_id, attrs in graph.nodes(data=True)
        if attrs.get("kind") == "RollUpSummary"
        and attrs.get("sobject") == "Opportunity"
    )
    # Graph node uses the RollUpSummary kind prefix (parser id is Field:...).
    assert rollup_id == "RollUpSummary:Opportunity.Total_Discounted_Lines__c"
    summarizes = _edge(graph, rollup_id, "SObject:OpportunityLineItem")
    assert summarizes["rel"] == "SUMMARIZES_CHILD"
    assert summarizes["confidence"] == "STATIC_VERIFIED"
    assert "summarizedField" in summarizes["evidence"]
    cascades = _edge(graph, rollup_id, OPP_HUB)
    assert cascades["rel"] == "CASCADES_PARENT_SAVE"
    assert cascades["confidence"] == "STATIC_VERIFIED"


def test_s4_workflow_links_opportunity_and_shares_sync_field_with_flow():
    graph = _synthetic_graph()
    undirected = graph.to_undirected()
    assert OPP_HUB in undirected[WORKFLOW]
    on_edge = _edge(graph, OPP_HUB, WORKFLOW)
    assert on_edge["rel"] == "WORKFLOW_ON" and on_edge["confidence"] == "STATIC_VERIFIED"
    workflow_write = _edge(graph, WORKFLOW, SYNC_FIELD)
    assert workflow_write["rel"] == "UPDATES_FIELD"
    flow_write = _edge(graph, SYNC_FLOW, SYNC_FIELD)
    assert flow_write["rel"] == "UPDATES_FIELD"
    interaction = _edge(graph, WORKFLOW, SYNC_FLOW)
    assert interaction["rel"] == "SAVE_ORDER_INTERACTION"
    assert interaction["confidence"] == "STATIC_VERIFIED"
    assert "Sync_Status__c" in interaction["evidence"]


def test_extract_opportunity_subgraph_timeline_ascending_save_order():
    graph = _synthetic_graph()
    subgraph = extract_sobject_subgraph(graph, ["Opportunity"], max_hops=2)
    steps = [entry["step"] for entry in subgraph["execution_timeline"]]
    # No step-4 component is attached to Opportunity: OpportunityTrigger is
    # step 8 (after update); step 4 in the fixture is Trigger:AccountTrigger
    # on Account, three undirected hops from SObject:Opportunity.
    assert steps == sorted(steps)
    # Two step-14 flows appear; distinct steps present on Opportunity:
    assert sorted(set(steps)) == [5, 8, 10, 14, 16]
    node_steps = [
        min(node["save_order_steps"]) if node["save_order_steps"] else 10**9
        for node in subgraph["nodes"]
    ]
    assert node_steps == sorted(node_steps)
    for edge in subgraph["edges"]:
        assert edge["rel"] and edge["confidence"] in {"STATIC_VERIFIED", "INFERRED"}
        assert edge["evidence"]
    account_sub = extract_sobject_subgraph(graph, ["Account"], max_hops=1)
    assert [e["step"] for e in account_sub["execution_timeline"]] == [4]


def test_dynamic_apex_edges_are_inferred_not_static_verified():
    dynamic = ParsedComponent(
        component_id="Apex:DynamicHandler",
        kind="ApexClass",
        file_path="classes/DynamicHandler.cls",
        raw_text=(
            "public class DynamicHandler {\n"
            "  public static void run() {\n"
            "    List<Account> rows = Database.query("
            "'SELECT Id FROM Account WHERE Id != null');\n"
            "    Object handler = Type.forName('AccountTriggerHandler');\n"
            "  }\n"
            "}\n"
        ),
        references={
            "sobjects": ["Account"],
            "dynamic_soql": ["Database.query"],
            "reflection": ["AccountTriggerHandler"],
            "classes": ["AccountTriggerHandler"],
        },
    )
    handler = ParsedComponent(
        component_id="Apex:AccountTriggerHandler",
        kind="ApexClass",
        file_path="classes/AccountTriggerHandler.cls",
        raw_text="public class AccountTriggerHandler {}\n",
        references={"sobjects": ["Account"]},
    )
    field = ParsedComponent(
        component_id="Field:Account.Health_Status__c",
        kind="ObjectField",
        sobject="Account",
        file_path="objects/Account/fields/Health_Status__c.field-meta.xml",
        references={"fields": ["Health_Status__c"], "sobjects": ["Account"]},
    )
    graph = build_dependency_graph([dynamic, handler, field], [])
    soql_edge = _edge(graph, "Apex:DynamicHandler", ACCOUNT_HUB)
    assert soql_edge["rel"] == "DYNAMIC_APEX_REF"
    assert soql_edge["confidence"] == "INFERRED"
    assert "Database.query" in soql_edge["evidence"]
    reflection_edge = _edge(graph, "Apex:DynamicHandler", "Apex:AccountTriggerHandler")
    assert reflection_edge["rel"] == "DYNAMIC_APEX_REF"
    assert reflection_edge["confidence"] == "INFERRED"
    assert "Type.forName" in reflection_edge["evidence"]
    dynamic_edges = [
        data for _, _, data in graph.edges(data=True) if data["rel"] == "DYNAMIC_APEX_REF"
    ]
    assert dynamic_edges
    assert all(data["confidence"] == "INFERRED" for data in dynamic_edges)
    assert graph_stats(graph)["inferred"] >= 2


def test_oss_dreamhouse_graph_builds_and_export_round_trips():
    components = parse_sfdx_directory(OSS_ROOT)
    findings = run_static_rules(components)
    graph = build_dependency_graph(components, findings)
    stats = graph_stats(graph)
    print(
        "oss_dreamhouse STATIC_VERIFIED="
        f"{stats['static_verified']} INFERRED={stats['inferred']} "
        f"nodes={stats['node_count']} edges={stats['edge_count']}"
    )
    assert stats["static_verified"] > 0
    assert stats["inferred"] > 0
    assert stats["static_verified"] + stats["inferred"] == stats["edge_count"]
    exported = export_graph_json(graph)
    round_tripped = json.loads(json.dumps(exported))
    assert round_tripped == exported
    assert len(round_tripped["nodes"]) == stats["node_count"]
    assert len(round_tripped["links"]) == stats["edge_count"]
    for link in round_tripped["links"]:
        assert link["rel"] and link["evidence"]
        assert link["confidence"] in {"STATIC_VERIFIED", "INFERRED"}
