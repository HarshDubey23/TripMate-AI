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
    graph = StateGraph(TripState)
    graph.add_node("supervisor", agents.supervisor)
    graph.add_node("destination", agents.destination)
    graph.add_node("transport", agents.transport)
    graph.add_node("stay", agents.stay)
    graph.add_node("itinerary", agents.itinerary)
    graph.add_node("budget", agents.budget)
    graph.add_node("approval", agents.approval)

    # A partial brief ends the current turn. A complete one launches three workers.
    graph.add_edge(START, "supervisor")
    graph.add_conditional_edges(
        "supervisor",
        agents.route_after_supervisor,
        {"end": END, "destination": "destination", "transport": "transport", "stay": "stay"},
    )
    graph.add_edge(["destination", "transport", "stay"], "itinerary")
    graph.add_edge("itinerary", "budget")

    # A cheaper room changes the total without invalidating the daily itinerary.
    graph.add_conditional_edges("budget", agents.route_after_budget, {"stay": "stay", "approval": "approval"})
    graph.add_conditional_edges("stay", agents.route_after_stay, {"budget": "budget", "end": END})

    # Approval pauses inside the node. Only a revision sends us back to the start.
    graph.add_conditional_edges(
        "approval", agents.route_after_approval, {"supervisor": "supervisor", "end": END}
    )
    return graph.compile(checkpointer=checkpointer)
