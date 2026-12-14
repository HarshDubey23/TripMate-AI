"""The LangGraph workflow: plan -> research subgraph -> itinerary -> budget check (retry up to 3x) -> approval.

 START -> supervisor --(missing details)--> END (asks the user)
              |
   research subgraph (app/research.py): destination | transport | stay, in parallel
              |
          itinerary -> budget --(over budget, round < 3)--> stay -> budget
                           |
                       approval  --(changes requested)--> supervisor
                           |
                          END (approved: saved to trip history)
"""

from langgraph.graph import END, START, StateGraph

from app import agents
from app.research import build_research_graph
from app.state import TripState


def build_graph(checkpointer=None):
    graph = StateGraph(TripState)
    graph.add_node("supervisor", agents.supervisor)
    graph.add_node("research", build_research_graph())
    graph.add_node("stay", agents.stay)  # budget retries only: re-picks from the saved hotel list
    graph.add_node("itinerary", agents.itinerary)
    graph.add_node("budget", agents.budget)
    graph.add_node("approval", agents.approval)

    # A partial brief ends the current turn. A complete one starts the research subgraph.
    graph.add_edge(START, "supervisor")
    graph.add_conditional_edges("supervisor", agents.route_after_supervisor, {"end": END, "research": "research"})
    graph.add_edge("research", "itinerary")
    graph.add_edge("itinerary", "budget")

    # A cheaper room changes the total without invalidating the daily itinerary.
    graph.add_conditional_edges("budget", agents.route_after_budget, {"stay": "stay", "approval": "approval"})
    graph.add_edge("stay", "budget")

    # Approval pauses inside the node. Only a revision sends us back to the start.
    graph.add_conditional_edges(
        "approval", agents.route_after_approval, {"supervisor": "supervisor", "end": END}
    )
    return graph.compile(checkpointer=checkpointer)
