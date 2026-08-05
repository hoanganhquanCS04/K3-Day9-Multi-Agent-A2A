"""Wire the agents into a LangGraph: fan-out -> fan-in -> policy -> verify."""

from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from src.data.loader import Dataset
from src.graph.nodes import (
    make_coordinator,
    make_domain_agent,
    make_policy_agent,
    make_repair,
    make_verifier,
    route_after_verify,
)
from src.graph.state import CaseState
from src.trace import TraceWriter

DOMAIN_AGENTS = ("order_seller_agent", "payment_agent", "delivery_agent")


def build_graph(dataset: Dataset, trace: TraceWriter):
    graph = StateGraph(CaseState)

    graph.add_node("coordinator", make_coordinator(dataset, trace))
    for agent in DOMAIN_AGENTS:
        graph.add_node(agent, make_domain_agent(agent, trace))
    graph.add_node("policy_agent", make_policy_agent(trace))
    graph.add_node("verifier_agent", make_verifier(dataset, trace))
    graph.add_node("repair", make_repair(dataset, trace))

    graph.add_edge(START, "coordinator")
    # Fan-out: the three domain agents run concurrently, each on its own grant.
    for agent in DOMAIN_AGENTS:
        graph.add_edge("coordinator", agent)
        # Fan-in: LangGraph waits for all three before the policy agent runs.
        graph.add_edge(agent, "policy_agent")

    graph.add_edge("policy_agent", "verifier_agent")
    graph.add_conditional_edges(
        "verifier_agent",
        route_after_verify,
        {"done": END, "repair": "repair"},
    )
    graph.add_edge("repair", "verifier_agent")

    return graph.compile()
