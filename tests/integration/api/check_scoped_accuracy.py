"""Live isolated SIM_A API fixture. Reads provisioned test grants, never prints credentials."""
import json
import os
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from services.api.auth import issue_token, load_jwt_secret


def get(subject, route, expected=200):
    with open(os.environ["STOKORA_AUTHORIZATION_FILE"], encoding="utf-8") as stream:
        grants = json.load(stream)
    tenant = "SIM_B" if subject == "other_tenant" else "SIM_A"
    grant = grants[tenant][subject]
    now = int(time.time())
    token = issue_token(dict(sub=subject, tenant_id=tenant, iat=now, exp=now + 120,
                             **{key: grant[key] for key in ("sites", "roles", "products", "datasets")}),
                        load_jwt_secret())
    request = Request("http://127.0.0.1:8000/api/v1/" + route, headers={"Authorization": "Bearer " + token})
    try:
        with urlopen(request, timeout=100) as response:
            assert response.status == expected
            return json.load(response)
    except HTTPError as exc:
        assert exc.code == expected, (subject, route, exc.code)


if __name__ == "__main__":
    get("wrong_dataset", "forecasts/models", 403)
    get("wrong_dataset", "inventory/metrics", 403)
    get("one_product", "forecasts/daily?product_id=SKU_002", 403)
    get("one_product", "exports/alerts.csv?site_id=SIM_SITE_2", 403)
    print("PASS dataset, product and site denials")
    for subject in ("one_product", "other_tenant"):
        daily = get(subject, "forecasts/daily?limit=200")
        assert all(r["tenant_id"] == ("SIM_A" if subject == "one_product" else "SIM_B")
                   and r["site_id"] == "SIM_SITE_1" and r["product_id"] == "SKU_001" for r in daily["items"])
        scores = get(subject, "forecasts/models")["items"]
        if daily["total_count"]:
            assert 0 < scores[0]["sample_count"] <= daily["total_count"] < 48761
        else:
            assert not scores
        print("PASS", subject, daily["total_count"], scores[0]["sample_count"] if scores else 0)
    assert get("one_product", "forecasts/models")["cache_hit"]
