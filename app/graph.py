"""The LangGraph workflow: plan -> research in parallel -> itinerary -> budget check (retry up to 3x) -> human approval.

    START -> supervisor --(missing details)--> END (asks the user)
                 |
       +---------+----------+
   destination transport   stay        (run in parallel)
       +---------+----------+
                 v
             itinerary -> budget --(over budget, round < 3)--> stay -> budget
                              |
                          approval  --(changes requested)--> supervisor
                              |
                             END (approved: saved to trip history)
"""
from langgraph.graph import END, START, StateGraph

from app import agents
from app.state import TripState


def build_graph(checkpointer=None):
    g = StateGraph(TripState)
    for name in ("supervisor", "destination", "transport", "stay", "itinerary", "budget", "approval"):
        g.add_node(name, getattr(agents, name))

    g.add_edge(START, "supervisor")
    g.add_conditional_edges("supervisor", agents.route_after_supervisor,
                            {"end": END, "destination": "destination", "transport": "transport", "stay": "stay"})
    g.add_edge(["destination", "transport", "stay"], "itinerary")  # waits for all three
    g.add_conditional_edges("stay", agents.route_after_stay, {"budget": "budget", "end": END})
    g.add_edge("itinerary", "budget")
    g.add_conditional_edges("budget", agents.route_after_budget, {"stay": "stay", "approval": "approval"})
    g.add_conditional_edges("approval", agents.route_after_approval, {"supervisor": "supervisor", "end": END})
    return g.compile(checkpointer=checkpointer)
