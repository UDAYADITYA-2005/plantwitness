"""Join reports of one accident and show where they disagree."""
import re
from collections import defaultdict
from difflib import SequenceMatcher

GENERIC = {"factory", "company", "industry", "industries", "pvt", "private", "ltd", "limited", "mill", "plant", "unit", "the",
           "steel", "bar", "rod", "sariya", "saria", "plywood"}


def name_key(name):
    words = re.findall(r"\w+", name.lower())
    return " ".join([w for w in words if w not in GENERIC] or words)


def alike(field, a, b):
    if field == "factory_name":
        return SequenceMatcher(None, name_key(a), name_key(b)).ratio() >= 0.8
    if field in ("town", "district"):
        return SequenceMatcher(None, a.lower(), b.lower()).ratio() >= 0.7
    return a.strip().lower() == b.strip().lower()


def groups(ids, same_pairs):
    parent = {i: i for i in ids}

    def find(i):
        while parent[i] != i:
            i = parent[i]
        return i
    for a, b in same_pairs:
        parent[find(a)] = find(b)
    out = defaultdict(list)
    for i in ids:
        out[find(i)].append(i)
    return list(out.values())


def merge_reports(reports):
    """reports: [{"publisher", "url", "facts"}]. Each fact ends up agreed, disputed or from one source."""
    record = {"sources": [{"publisher": r["publisher"], "url": r["url"]} for r in reports], "facts": {}}
    for field in sorted({k for r in reports for k in r["facts"]}):
        said = [(r["facts"][field], r["publisher"]) for r in reports if field in r["facts"]]
        if field in ("cause", "site_type"):
            status = "as reported"      # free text: never claim two wordings agree or clash
        elif any(not alike(field, a, b) for i, (a, _) in enumerate(said) for b, _ in said[i + 1:]):
            status = "disputed"
        elif len({p for _, p in said}) >= 2:
            status = "agreed"
        else:
            status = "one source"
        record["facts"][field] = {"status": status, "said": [{"value": v, "publisher": p} for v, p in said]}
    # A wrong name can hurt a real business, so a name is shown only when two publishers agree on it.
    name = record["facts"].get("factory_name")
    record["show_factory_name"] = bool(name and name["status"] == "agreed")
    return record
