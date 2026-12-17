"""Standalone model selection and pricing for Python 3.10+. No local configuration or storage."""
from dataclasses import dataclass
import json
from typing import Callable, NamedTuple
import urllib.request

UNIT = 100_000_000  # Integer accounting units per USD.


class Model(NamedTuple):
    name: str
    input_cents_per_million: int

    def cost_units(self, inputs: int, outputs: int, *, long_context: bool = False) -> int:
        """Estimate standard uncached usage in units of 1/100,000,000 USD."""
        if type(inputs) is not int or type(outputs) is not int or min(inputs, outputs) < 0:
            raise ValueError("Token counts must be nonnegative integers")
        return self.input_cents_per_million * (inputs + 5 * outputs) * (2 if long_context or inputs > 272000 else 1)


# Standard USD per million tokens, expressed as cents. 2026-12-13.
MODELS = {"luna": Model("gpt-6-luna", 10),
          "terra": Model("gpt-6.1-terra", 100), "sol": Model("gpt-6.2-sol", 200),
          "astra": Model("gpt-6.3-astra", 800)}

MODES = {"economy": "terra", "standard": "sol", "deep": "astra"}


@dataclass(frozen=True)
class ScopePolicy:
    """Assign a reviewer to each level of reasoning."""
    local: str = "sol"
    bounded: str = "sol"
    deep: str = "astra"
    lookup: str = "luna"
    financial_threshold: float = 0.50

    def __post_init__(self):
        if not 0 <= self.financial_threshold <= 1:
            raise ValueError("Invalid financial confidence threshold")
        for alias in (self.lookup, self.local, self.bounded, self.deep):
            if alias not in MODELS:
                raise ValueError(f"Unknown model alias: {alias}")


REVIEW_TYPES = ("financial", "qualification", "architecture")


def review_route(decision: dict, review_type: str | None = None,
                 policy: ScopePolicy = ScopePolicy(), *, history=()) -> dict:
    """Preserve Jev's original scope alongside the effective routing decision."""
    scope = decision["scope"]
    if scope not in SCOPE["criteria"] or (review_type is not None and review_type not in REVIEW_TYPES):
        raise ValueError("Invalid classification or review type")
    reason = "classified_scope"
    if review_type in ("qualification", "architecture"):
        scope, reason = "deep", review_type
    elif review_type == "financial" and decision["confidence"] < policy.financial_threshold:
        scope, reason = "deep", "low_financial_confidence"
    if scope != "deep" and ("scope" in history or "architecture" in history):
        scope, reason = "deep", "historical_scope"
    elif scope in ("lookup", "local") and history:
        scope, reason = "bounded", "historical_check"
    return dict(decision, review_type=review_type, reason=reason, effective_scope=scope,
                reviewer=select_model("intelligent", scope=scope, policy=policy))


def select_model(mode: str = "standard", *, scope: str | None = None,
                 policy: ScopePolicy = ScopePolicy()) -> str:
    """Return an alias without making a network request or authorizing a charge."""
    if mode == "intelligent":
        if scope not in SCOPE["criteria"]:
            raise ValueError("Intelligent mode requires a valid task scope")
        return getattr(policy, scope)
    if scope is not None or mode not in MODES:
        raise ValueError("Choose a fixed mode without a scope, or intelligent with a scope")
    return MODES[mode]


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


JEV_MODEL = "jev-1.14.0"
SCOPE = {
    "criteria": {
        "bounded": "Routine refactoring, calculation or edge case within one workflow, without deciding accounting basis or reconciling conflicting sources.",
        "deep": "Financial qualification or accounting logic, including whether a filing supports a reported amount, period or attribution. Also conflicting evidence, cross-component proof, concurrent failure modes or architecture.",
        "local": "Check one operation or function using directly supplied values. No dependency tracing.",
        "lookup": "Direct lookup, transcription, presence or naming check. No computation or tracing of behavior."
    },
    "instructions": "What reasoning does the requested review require? Classify the work needed, ignoring how important the topic sounds. Prefer deep for these decisions even inside one function. Otherwise use the least complex sufficient class.",
    "type": "choice"
}


DEVELOPMENT_POLICY = ScopePolicy(local="terra")
ACTIONS = ("investigate", "design", "implement")


def automatic_mode(role: str, action: str | None, file_count: int) -> str:
    """Conservative baseline for the delegation benchmark."""
    if role in ("finance", "project") or action == "design" or file_count >= 5:
        return "deep"
    return "standard"


def policy_for(action: str | None) -> ScopePolicy:
    if action is None:
        return ScopePolicy()
    if action not in ACTIONS:
        raise ValueError("Choose a development action")
    return DEVELOPMENT_POLICY


def route(task: str, *, mode: str = "standard", tokens: tuple[int, int] | None = None,
          classifier: Callable[[str], dict] | None = None, action: str | None = None,
          review_type: str | None = None) -> dict:
    """Recommend a model without submitting the task or opening a project."""
    if not task.strip():
        raise ValueError("Supply a task")
    if tokens is not None and (len(tokens) != 2 or any(type(n) is not int or n < 0 for n in tokens)):
        raise ValueError("Supply both nonnegative input and output token counts")
    if review_type is not None and (mode != "intelligent" or review_type not in REVIEW_TYPES):
        raise ValueError("Choose a valid review type with intelligent mode")
    policy = policy_for(action)
    routing = None
    if mode == "intelligent":
        if classifier is None:
            raise ValueError("Intelligent mode requires a classifier")
        decision = classifier(task)
        if not isinstance(decision, dict) or decision.get("scope") not in SCOPE["criteria"]:
            raise ValueError("Invalid classifier scope")
        confidence = decision.get("confidence")
        if type(confidence) not in (int, float) or not 0 <= confidence <= 1:
            raise ValueError("Invalid classification confidence")
        routing = review_route(decision, review_type, policy)
        alias = routing["reviewer"]
    else:
        alias = select_model(mode)
    model = MODELS[alias]
    return dict(alias=alias, model=model.name, routing=routing,
                estimated_usd=None if tokens is None else model.cost_units(*tokens) / UNIT)


def development_scope(action: str) -> dict:
    return {
        "criteria": {
            "lookup": "Direct lookup, documentation, examples, spelling or mechanical text change. No behavior decisions.",
            "local": "Simple unit test for a specified result or a single mechanical condition with explicit expected behavior.",
            "bounded": "Diagnose or fix behavior, refactor helpers or migrate callers in one workflow. Includes localized bug fixes with tests.",
            "deep": "Accounting interpretation, financial qualification, conflicting evidence, irreversible storage changes, concurrency or cross-system architecture, even in one function."
        },
        "instructions": f"Development action: {action}. Classify the requested work by reasoning and consequences. Prioritize deep risks. Otherwise use the simplest sufficient class. Ignore file length.",
        "type": "choice"
    }


LESSON_MATCH = {
    "type": "choice",
    "criteria": {"answers": "It supplies a missing fact needed for this exact decision.",
                 "unrelated": "It concerns a different decision or adds nothing needed."},
}


def classification_body(task, question, lessons=()):
    if len(lessons) > 3:
        raise ValueError("At most three lesson candidates")
    questions = {"scope": question}
    state = {"task": task}
    for i, text in enumerate(lessons):
        key = f"lesson_{i}"
        state[key] = text
        questions[key] = dict(LESSON_MATCH, instructions=f"What does `{key}` establish for `task`?")
    return {"model": JEV_MODEL, "state": state if lessons else task, "questions": questions}


def classify(task: str, *, api_key: str, instructions: str = SCOPE["instructions"],
             action: str | None = None, lessons=()) -> dict:
    """Classify scope and, when supplied, judge the ranked lessons in the same request."""
    if not task.strip() or not api_key.strip() or not instructions.strip():
        raise ValueError("Supply a task, classification instructions and a TypeSafe key")
    question = development_scope(action) if action else dict(SCOPE, instructions=instructions)
    body = classification_body(task, question, lessons)
    request = urllib.request.Request("https://api.typesafe.ai/v1/systemone", data=json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(),
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + api_key})
    with urllib.request.build_opener(NoRedirect()).open(request, timeout=30) as response:
        data = json.load(response)
    try:
        answer = data["answers"]["scope"]
        choice, confidence = answer["choice"], answer["confidence"]
        tokens = data["usage"]["input_tokens"]
        if (data["model"] != JEV_MODEL or choice not in SCOPE["criteria"]
                or type(confidence) not in (int, float) or not 0 <= confidence <= 1
                or type(tokens) is not int or tokens <= 0):
            raise ValueError("Invalid TypeSafe decision")
        decision = dict(scope=choice, confidence=confidence, model=JEV_MODEL, input_tokens=tokens)
        if lessons:
            matches = [data["answers"][f"lesson_{i}"]["choice"] for i in range(len(lessons))]
            if any(value not in LESSON_MATCH["criteria"] for value in matches):
                raise ValueError("Invalid lesson decision")
            decision["lesson_index"] = matches.index("answers") if "answers" in matches else None
    except (KeyError, TypeError):
        raise ValueError("Incomplete TypeSafe decision") from None
    return decision
