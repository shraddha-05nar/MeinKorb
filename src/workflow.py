"""Explicit extract -> validate -> review state. LangGraph optional, deterministic fallback."""
from typing import TypedDict
from .receipt import Receipt,parse,validate
from .ai import extract_with_llm
class State(TypedDict,total=False):
    text:str
    use_ai:bool
    consent:bool
    result:dict
    issues:list
    warning:str
    status:str
def extract(state):
    r=parse(state["text"]);warning=""
    if state.get("use_ai"):
        try:r=extract_with_llm(state["text"],state.get("consent",False))
        except Exception:warning="Remote extraction unavailable or invalid; baseline used."
    return {"result":r.model_dump(mode="json"),"warning":warning}
def verify(state):
    r=Receipt.model_validate(state["result"]);_,issues=validate(r)
    return {"issues":issues}
def review(state):return {"status":"review"}
def process(text,use_ai=False,consent=False):
    state={"text":text,"use_ai":use_ai,"consent":consent}
    try:
        from langgraph.graph import StateGraph,START,END
    except ImportError:
        for f in (extract,verify,review):state.update(f(state))
        return state
    g=StateGraph(State);g.add_node("extract",extract);g.add_node("validate",verify);g.add_node("review",review)
    g.add_edge(START,"extract");g.add_edge("extract","validate");g.add_edge("validate","review");g.add_edge("review",END)
    return g.compile().invoke(state)
