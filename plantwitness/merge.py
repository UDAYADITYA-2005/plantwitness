"""Join reports of one accident and show where they disagree."""
import re
from collections import defaultdict
from difflib import SequenceMatcher

GENERIC = {"factory", "company", "industry", "industries", "pvt", "private", "ltd", "limited", "mill", "plant", "unit", "the",
           "steel", "bar", "rod", "sariya", "saria", "sarai", "plywood"}


def name_key(name):
    words = re.findall(r"\w+", name.lower())
    return " ".join([w for w in words if w not in GENERIC] or words)


def sound(name):
    """One spelling for the ways an Indian name is written in English: Navalpuri and Nabalpuri, but not Rampur and Raipur."""
    s = re.sub(r"[^a-z]", "", name.lower())
    for old, new in (("ph", "f"), ("ck", "k"), ("c(?!h)", "k"), ("q", "k"), ("[vw]", "b"), ("z", "j"), ("(?<=[^aeiou])h", ""), ("ee", "i"), ("a?oo?|a?u|ou", "u"), ("e", "i")):
        s = re.sub(old, new, s)
    s = re.sub(r"(.)\1+", r"\1", s)
    return s[:1] + s[1:-1].replace("a", "") + s[1:][-1:]      # an "a" inside a name comes and goes: Devsara, Devasara


def one_name(a, b):
    """True if two factory names sound the same, give or take an English plural or a final "ma", which is Gujarati for "in"."""
    a, b = (" ".join(re.sub(r"(?<=[^aiou])s$", "", w) for w in re.sub(r" ma$", "", name_key(n)).split()) for n in (a, b))
    return sound(a) == sound(b)


def place(name):
    return re.sub(r"\s*\bdistrict\b\s*", " ", name.lower()).strip()


def near_spelling(a, b):
    return SequenceMatcher(None, place(a), place(b)).ratio() >= 0.7


def alike(field, a, b):
    if field == "factory_name":
        return SequenceMatcher(None, name_key(a), name_key(b)).ratio() >= 0.8 and one_name(a, b)
    if field in ("town", "district"):
        return near_spelling(a, b) and sound(place(a)) == sound(place(b))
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


def within(town, larger):
    """True if this town gives the larger place its name, as Lakhimpur does for Lakhimpur Kheri district."""
    first = " ".join(place(larger).split()[:len(place(town).split())])
    return near_spelling(town, larger) and sound(place(town)) == sound(first)


def nested(a, b):
    """True if one report's town is the larger town or district that the other report puts its village in."""
    return any(alike("town", x["town"], y[k]) or within(x["town"], y[k]) for x, y in ((a, b), (b, a)) for k in ("near_town", "district") if k in y)


def merge_reports(reports):
    """reports: [{"publisher", "url", "facts"}]. Each fact ends up agreed, consistent (a village and its town), disputed or from one source."""
    record = {"sources": [{"publisher": r["publisher"], "url": r["url"]} for r in reports], "facts": {}}
    for field in sorted({k for r in reports for k in r["facts"]}):
        having = [r for r in reports if field in r["facts"]]
        said = [(r["facts"][field], r["publisher"]) for r in having]
        clash = [(a["facts"], b["facts"]) for i, a in enumerate(having) for b in having[i + 1:]
                 if not alike(field, a["facts"][field], b["facts"][field])]
        if field in ("cause", "site_type", "near_town"):
            status = "as reported"      # free text, or one of several towns nearby: never claim they agree or clash
        elif any(field != "town" or not nested(a, b) for a, b in clash):
            status = "disputed"
        elif clash:
            status = "consistent"
        elif len({p for _, p in said}) >= 2:
            status = "agreed"
        else:
            status = "one source"
        record["facts"][field] = {"status": status, "said": [{"value": v, "publisher": p} for v, p in said]}
    # A wrong name can hurt a real business, so a name is shown only when two publishers agree on it.
    name = record["facts"].get("factory_name")
    record["show_factory_name"] = bool(name and name["status"] == "agreed")
    return record
