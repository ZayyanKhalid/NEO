"""LangGraph state machine. Every agent reports back to the coordinator, which chooses what runs next.

The doctor's stops are real interrupts: the graph cannot move past them without a stored decision.
"""
import sqlite3
import threading
from functools import lru_cache
from typing import Annotated, TypedDict

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from agents import coordinator as co
from agents import nodes as n
from app.config import settings


def merge(a: dict | None, b: dict | None) -> dict:
    """Agents that run side by side each add their own part. None takes an entry out."""
    return {k: v for k, v in {**(a or {}), **(b or {})}.items() if v is not None}


class State(TypedDict, total=False):
    """Ids and flags only. Clinical text never enters the checkpoint store."""
    job_id: str
    mode: str
    areas: int
    previous: bool
    flags: Annotated[dict, merge]
    done: Annotated[dict, merge]
    passed: list
    tried: list
    plan: list
    go: list
    ask: dict | None
    decision: dict | None
    ended: str
    missing_info: list
    report_id: str


def doctor(state: State) -> dict:
    return {"decision": interrupt(state["ask"])}


def build_graph() -> StateGraph:
    g = StateGraph(State)
    g.add_node("coordinator", n.coordinator)
    g.add_node(co.DOCTOR, doctor)
    g.add_edge(START, "coordinator")
    names = [*co.DRAFT, *co.RELEASE]
    for name in names:
        g.add_node(name, n.RUN[name])
    for name in (*names, co.DOCTOR):
        g.add_edge(name, "coordinator")
    g.add_conditional_edges("coordinator", lambda s: [END if x == co.END else x for x in s["go"]], [*names, co.DOCTOR, END])
    return g


_lock = threading.Lock()


@lru_cache(maxsize=1)
def _compiled():
    conn = sqlite3.connect(settings().data_dir / "checkpoints.db", check_same_thread=False, timeout=30)
    conn.execute("PRAGMA journal_mode=WAL")
    return build_graph().compile(checkpointer=SqliteSaver(conn))


def compiled():
    with _lock:
        return _compiled()
