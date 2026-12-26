"""The two decisions the product rests on. Prism gives probabilities; the rules here decide."""

MAX_CHARS = 6000

ACCEPT_AT = 0.80      # below this, a person checks whether it is a workplace accident
SAME_AT = 0.80        # at or above: merge the two reports
DIFFERENT_AT = 0.20   # at or below: keep them apart. In between: a person checks

KINDS = ("workplace_accident", "other_accident", "not_one_event")


def kind_questions():
    return {"kind": {
        "type": "choice",
        "instructions": "What does this Indian news article report?",
        "criteria": {
            "workplace_accident": (
                "One specific accident that killed or injured someone while they were doing their job, "
                "for example in a factory, kiln, mine, warehouse, power network or construction site."),
            "other_accident": (
                "A specific accident that did not happen while doing a job: on a road while travelling, at home, "
                "or in public. This applies even if the person hurt is described as a worker or labourer."),
            "not_one_event": (
                "Not a report of one specific accident: yearly totals, a compensation scheme, "
                "a policy, an opinion, or something unrelated."),
        }}}


def same_event_questions():
    return {"same_event": {
        "type": "noul",
        "instructions": (
            "Do report_a and report_b describe the same accident? Newspapers often disagree on age, cause, "
            "spelling or factory name for one accident, so small differences do not make it a different one. "
            "A different date of accident, a different town, or a clearly different kind of accident does."),
    }}


def classify(api, article):
    a = api.decide({"published": article["published"], "article": article["text"][:MAX_CHARS]}, kind_questions())["kind"]
    p = a.probabilities[a.choice]
    return {"kind": a.choice, "p": p, "action": "accept" if p >= ACCEPT_AT else "review"}


def same_event(api, a, b):
    p = api.decide({
        "report_a": {"published": a["published"], "text": a["text"][:MAX_CHARS]},
        "report_b": {"published": b["published"], "text": b["text"][:MAX_CHARS]},
    }, same_event_questions())["same_event"].noul
    return {"p": p, "action": decide_same(p)}


def decide_same(p):
    return "merge" if p >= SAME_AT else "separate" if p <= DIFFERENT_AT else "review"
