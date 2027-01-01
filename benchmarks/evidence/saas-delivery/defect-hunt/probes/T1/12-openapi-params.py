"""R4 seen by generated clients: bounds, defaults and values in the OpenAPI document; all optional."""
from common import *
def check(V, a):
    ps = {p["name"]: p for p in a.c.get(a.url + "/openapi.json").json()["paths"]["/api/v1/items/"]["get"]["parameters"]}
    s = {k: p["schema"] for k, p in ps.items()}; f = lambda k, *n: tuple(s[k].get(x) for x in n)
    srch = s["search"].get("anyOf", [s["search"]])[0]
    ok = set(s) == {"skip", "limit", "search", "sort_by", "sort_order"} and not any(p["required"] for p in ps.values()) and f("limit", "minimum", "maximum", "default") == (1, 100, 100) and f("skip", "minimum", "default") == (0, 0) and srch["maxLength"] == 100 and f("sort_by", "enum", "default") == (["created_at", "title"], "created_at") and f("sort_order", "enum", "default") == (["asc", "desc"], "desc")
    return ok, f"parameters {list(s)}"
run(check)
