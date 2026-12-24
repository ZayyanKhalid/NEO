"""The coordinator decides which agents run next, and changes the plan as results come in.

There is no fixed order. Each agent states what it needs and when it would be a waste of time. After every step the coordinator
looks at what is known, drops agents that are no longer useful, runs those that are ready and records why. Early stops, a second
look, a rewrite and the repair after a doctor's correction all come out of the same decision.

It uses rules, not a language model: in this product language models only search guidelines and write text. The same facts
always lead to the same decision, and every decision is kept with its reason.
"""
from collections.abc import Callable
from dataclasses import dataclass, field

FINAL = "final_review"
END = "end"
DOCTOR = "doctor"


@dataclass(frozen=True)
class Step:
    needs: tuple[str, ...] = ()
    skip: Callable[[dict], str | None] = lambda s: None  # a reason to leave it out, given what is known now
    vital: bool = False  # without it there is no report
    remeasured: bool = True  # must run again when the doctor corrects the outline


def flat(s):
    return "a single picture has no depth" if s["mode"] == "picture" else None


def empty(s):
    return "nothing is outlined" if s.get("areas") == 0 else None


DRAFT: dict[str, Step] = {
    "privacy": Step(vital=True),
    "preprocessing": Step(("privacy",), vital=True),
    "detection": Step(("preprocessing",), lambda s: "the AI cannot outline this scan" if s["mode"] == "manual" else None, remeasured=False),
    "segmentation": Step(("detection",), vital=True, remeasured=False),
    "explainability": Step(("segmentation",), lambda s: "attention maps are made for 3D scans only" if s["mode"] == "picture" else "no model ran" if s["mode"] == "manual" else empty(s), remeasured=False),
    "reconstruction": Step(("segmentation",), flat),
    "findings": Step(("segmentation",), lambda s: "one picture cannot show these findings reliably" if s["mode"] == "picture" else None),
    "comparison": Step(("segmentation",), lambda s: flat(s) or (None if s.get("previous") else "there is no earlier approved scan")),
    "tumour_assessment": Step(("segmentation", "findings"), vital=True),
    "research": Step(("tumour_assessment",)),
    "differential": Step(("research",), empty),
    "treatment": Step(("research",), empty),
    "reporting": Step(("tumour_assessment", "differential", "treatment", "comparison", "reconstruction", "explainability"), vital=True),
    "safety": Step(("reporting",), vital=True),
}
RELEASE: dict[str, Step] = {"monitoring": Step(), "education": Step(("monitoring",))}


@dataclass
class Choice:
    go: list[str]
    why: str
    update: dict = field(default_factory=dict)
    skipped: dict[str, str] = field(default_factory=dict)
    plan: list[str] = field(default_factory=list)  # what is still ahead
    changed: bool = False


def because(go: list[str], s: dict) -> str:
    """The result that makes these agents the right next step."""
    n = s.get("areas")
    found = f"{n} suspected area{'s are' if n != 1 else ' is'} outlined" if n else "Nothing is outlined"
    why = {
        "privacy": "Consent and identifiers come first. Nothing else may see the scan before that.",
        "preprocessing": "Consent is active and no name was seen, so the scan can be checked.",
        "detection": "The scan is good enough, so the imaging model" + (" can read it." if s["mode"] == "picture" else "s can read it."),
        "segmentation": "The doctor will draw the outline, so an empty one is prepared." if s["mode"] == "manual" else "The models have marked the scan, so it can be outlined and measured.",
        "reconstruction": f"{found}. The features and the 3D view depend only on the outline, so they run side by side.",
        "explainability": f"{found}, so it can be explained.",
        "findings": f"{found}, so its features can be measured.",
        "comparison": "An earlier approved scan exists, so the change in volume can be measured too.",
        "tumour_assessment": f"{found} and measured, so it can be described.",
        "research": "The findings are known, so the search can fit this patient.",
        "differential": "Guidance was found, so other causes and guideline items can be listed.",
        "treatment": "Guidance was found, so guideline items can be listed.",
        "reporting": "Everything the report needs is ready.",
        "safety": "A draft exists. Every claim in it is checked before the doctor sees it.",
        "monitoring": "Only an approved scan goes on the timeline.",
        "education": "The approved report can now be put in plain words.",
    }
    first = next((x for x in ("reconstruction", "findings", "differential") if x in go), go[0])
    return " ".join([why[first]] + ([why["comparison"]] if "comparison" in go and first != "comparison" else []))


def affected(changed: list[str]) -> set[str]:
    """Every agent whose result rests on something the doctor corrected."""
    out: set[str] = set()
    first = {"outline": "segmentation", "areas": "segmentation", "findings": "findings"}
    seen = [first[c] for c in changed]
    while seen:
        x = seen.pop()
        for name, st in DRAFT.items():
            if x in st.needs and st.remeasured and name not in out:
                out.add(name)
                seen.append(name)
    return out


def think(s: dict) -> Choice:
    """One decision. `s` holds only ids, flags and what each agent did, never clinical text."""
    done: dict = dict(s.get("done") or {})
    flags, passed, tried = s.get("flags") or {}, set(s.get("passed") or []), set(s.get("tried") or [])
    known = {**s, "done": done}
    up: dict = {}
    said: list[str] = []
    finished = lambda x: done.get(x) == "done"  # noqa: E731

    def result(go, why, **kw):
        put = {k: done.get(k) for k in {*done, *(s.get("done") or {})} if done.get(k) != (s.get("done") or {}).get(k)}
        up.update(kw)
        return Choice(go, " ".join([*said, why]), {**up, "done": put, "passed": sorted(passed), "tried": sorted(tried)})

    def ask(kind, why, **kw):
        c = result([DOCTOR], why, ask={"kind": kind, **kw})
        c.changed = kind != FINAL
        return c

    # 1. The doctor has just answered.
    d, kind = s.get("decision"), (s.get("ask") or {}).get("kind")
    replanned = False
    if d:
        up["decision"], up["ask"] = None, None
        act = d.get("action")
        if act in ("stop", "reject"):
            return result([END], "The doctor stopped the analysis." if act == "stop" else "The doctor rejected the report.", ended="stopped")
        if kind == FINAL and act == "correct":
            redo = affected(d.get("changed") or []) & set(done)
            for x in redo:
                done[x] = None
            passed.discard(FINAL)
            known["areas"] = up["areas"] = d.get("areas", s.get("areas"))
            said.append(f"The doctor corrected the {' and '.join(d.get('changed') or [])}, so only what rests on it is done again.")
            replanned = True
        elif kind == "step_failed":
            for x in [k for k, v in done.items() if v == "failed"]:
                done[x] = None if act == "retry" else "without"
                if x == "detection" and act != "retry":
                    known["mode"] = up["mode"] = "manual"
                    passed.add("quality_review")
            if act == "retry":
                tried.discard("rewrite")
            said.append("The doctor asked for another try." if act == "retry" else "The doctor chose to go on without the failed step.")
            replanned = True
        else:
            passed.add(kind)
            passed |= {"results_conflict", "model_unsure"} if kind in ("results_conflict", "model_unsure") else set()
            said.append("The doctor approved the report." if kind == FINAL else "The doctor chose to go on.")
    done = known["done"] = {k: v for k, v in done.items() if v}
    mode = known["mode"]

    # 2. Reasons to stop early. Everything else becomes a flag on the final screen.
    failed = sorted(k for k, v in done.items() if v == "failed" and k in DRAFT)
    if failed:
        return ask("step_failed", "A step still failed after a retry.", steps=failed, can_skip=not any(DRAFT[x].vital for x in failed))
    if finished("privacy") and flags.get("burned_in") and "privacy_review" not in passed:
        return ask("privacy_review", "A name or number may be visible in the image.")
    if finished("privacy") and mode == "limited":
        return result([END], "This kind of scan can only be viewed, so there is nothing to draft.", ended="completed")
    if finished("preprocessing") and "quality_review" not in passed and (flags.get("insufficient") or mode == "manual"):
        return ask("quality_review", "The scan is poor or incomplete.", manual=mode == "manual")
    if finished("detection") and finished("segmentation") and mode in ("auto", "picture"):
        conflict, unsure = bool(flags.get("disagreement")), bool(flags.get("unsure"))
        if (conflict or unsure) and mode == "auto" and "second_look" not in tried:
            tried.add("second_look")
            for x in ("detection", "segmentation"):
                done.pop(x)
            said.append("The two models disagree about the outline." if conflict else "The model is unsure about the main area.")
            said.append("Before asking the doctor, both models look again at the scan and at its mirror image, and their answers are combined.")
            replanned = True
        elif conflict and "results_conflict" not in passed:
            return ask("results_conflict", "The models still disagree after a second look." if mode == "auto" else "The results conflict.")
        elif (unsure or flags.get("ood")) and "model_unsure" not in passed:
            return ask("model_unsure", "This scan is unlike the training scans." if flags.get("ood") else "The model is still unsure after a second look." if mode == "auto" else "The model is unsure about this picture.")

    # 3. The check found claims that no source supports: write the draft again without them, once.
    if finished("safety") and flags.get("unsupported"):
        if "rewrite" in tried:
            done["safety"] = "failed"
            return ask("step_failed", "The draft still holds unsupported claims after a rewrite.", steps=["safety"], can_skip=False)
        tried.add("rewrite")
        for x in ("reporting", "safety"):
            done.pop(x)
        said.append("The check found claims without support. The draft is written again without them and checked again.")
        replanned = True

    # 4. Otherwise run every agent that is still useful and has what it needs.
    approved = FINAL in passed
    steps = RELEASE if approved else DRAFT
    left = [k for k in steps if k not in done]

    def settled(k):  # done, or left out after everything before it is settled too
        return k in done or bool(steps[k].skip(known)) and all(settled(n) for n in steps[k].needs)

    skip = {k: steps[k].skip(known) for k in left if settled(k)}
    done.update(dict.fromkeys(skip, "skipped"))
    todo = [k for k in steps if k not in done and not steps[k].skip(known)]
    ready = [k for k in todo if all(settled(n) for n in steps[k].needs)]
    if ready:
        c = result(ready, "" if said else because(ready, known))
    elif approved:
        c = result([END], "Everything after approval is done.", ended="completed")
    else:
        tried.discard("rewrite")  # a later correction may need its own rewrite
        c = ask(FINAL, "The draft is written and checked. The doctor decides now.")
    c.why, c.skipped, c.plan = c.why.strip(), skip, [k for k in todo if k not in ready]
    c.update["plan"] = c.plan
    before = set(s.get("plan") or [])
    c.changed = replanned or bool(before and not approved and set(todo) != before)
    return c
