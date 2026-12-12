"""Fast trusted movie facts from Wikidata's public SPARQL endpoint."""

from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request
from datetime import datetime
from typing import Any, Optional

USER_AGENT = "SpoolForPlex/0.1 local consumer lookup"
SPARQL_URL = "https://query.wikidata.org/sparql"
API_URL = "https://www.wikidata.org/w/api.php"

_FACT_QUERY = """SELECT DISTINCT ?item ?releaseDate ?amount ?unit ?unitLabel ?budgetAmount ?budgetUnit ?budgetUnitLabel ?location ?locationLabel WHERE {
  ?item wdt:P345 "%s".
  OPTIONAL { ?item wdt:P577 ?releaseDate. }
  OPTIONAL { ?item wdt:P915 ?location. }
  OPTIONAL {
    ?item p:P2142 ?statement.
    ?statement psv:P2142 ?valueNode.
    ?valueNode wikibase:quantityAmount ?amount.
    OPTIONAL { ?valueNode wikibase:quantityUnit ?unit. }
  }
  OPTIONAL {
    ?item p:P2130 ?budgetStatement.
    ?budgetStatement psv:P2130 ?budgetValueNode.
    ?budgetValueNode wikibase:quantityAmount ?budgetAmount.
    OPTIONAL { ?budgetValueNode wikibase:quantityUnit ?budgetUnit. }
  }
  SERVICE wikibase:label { bd:serviceParam wikibase:language "en". }
} LIMIT 60"""

_ENTITY_PROPERTIES = {
    "directors": "P57",
    "screenwriters": "P58",
    "composers": "P86",
    "cinematographers": "P344",
    "production_companies": "P272",
    "based_on": "P144",
    "awards": "P166",
}


def imdb_id_from_guids(external_guids: dict[str, str]) -> Optional[str]:
    value = str((external_guids or {}).get("imdb") or "")
    match = re.search(r"tt\d+", value)
    return match.group(0) if match else None


def fetch_wikidata_api(params: dict[str, str], timeout: float) -> dict[str, Any]:
    url = API_URL + "?" + urllib.parse.urlencode(params)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def entity_labels(entity_ids: list[str], timeout: float) -> dict[str, str]:
    labels: dict[str, str] = {}
    unique_ids = list(dict.fromkeys(entity_ids))
    for index in range(0, len(unique_ids), 50):
        chunk = unique_ids[index : index + 50]
        payload = fetch_wikidata_api(
            {
                "action": "wbgetentities",
                "ids": "|".join(chunk),
                "props": "labels",
                "languages": "en",
                "format": "json",
            },
            timeout,
        )
        for entity_id, entity in payload.get("entities", {}).items():
            labels[entity_id] = str(entity.get("labels", {}).get("en", {}).get("value") or entity_id)
    return labels


def production_entity_facts(entity_id: str, timeout: float) -> dict[str, list[str]]:
    payload = fetch_wikidata_api(
        {
            "action": "wbgetentities",
            "ids": entity_id,
            "props": "claims",
            "format": "json",
        },
        timeout,
    )
    entity = payload.get("entities", {}).get(entity_id) or {}
    claims = entity.get("claims") or {}
    values: dict[str, list[str]] = {}
    all_ids: list[str] = []
    for fact_name, prop in _ENTITY_PROPERTIES.items():
        ids: list[str] = []
        for claim in claims.get(prop, []):
            value = claim.get("mainsnak", {}).get("datavalue", {}).get("value")
            if isinstance(value, dict) and value.get("id"):
                ids.append(str(value["id"]))
        values[fact_name] = list(dict.fromkeys(ids))
        all_ids.extend(values[fact_name])
    labels = entity_labels(all_ids, timeout) if all_ids else {}
    return {
        fact_name: [labels[item_id] for item_id in ids if labels.get(item_id)]
        for fact_name, ids in values.items()
    }


def fetch_film_facts(imdb_id: str, timeout: float = 5.0) -> dict[str, Any]:
    query = _FACT_QUERY % imdb_id.replace('"', "")
    url = SPARQL_URL + "?" + urllib.parse.urlencode({"query": query, "format": "json"})
    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/sparql-results+json",
            "User-Agent": USER_AGENT,
        },
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        payload = json.loads(response.read().decode("utf-8"))
    rows = payload.get("results", {}).get("bindings", [])
    entity_uri = str((rows[0].get("item", {}) if rows else {}).get("value") or "")
    entity_id = entity_uri.rsplit("/", 1)[-1] if entity_uri else ""
    release_dates = sorted(
        {
            str(row.get("releaseDate", {}).get("value") or "")
            for row in rows
            if row.get("releaseDate", {}).get("value")
        }
    )
    locations = sorted(
        {
            str(row.get("locationLabel", {}).get("value") or "")
            for row in rows
            if row.get("locationLabel", {}).get("value")
            and not str(row.get("locationLabel", {}).get("value") or "").startswith("Q")
        }
    )
    def collect_amounts(amount_field: str, unit_field: str, unit_label_field: str) -> dict[tuple[str, str], float]:
        collected: dict[tuple[str, str], float] = {}
        for row in rows:
            raw_amount = row.get(amount_field, {}).get("value")
            if raw_amount in {None, ""}:
                continue
            try:
                amount = float(raw_amount)
            except (TypeError, ValueError):
                continue
            unit_label = str(row.get(unit_label_field, {}).get("value") or "currency units")
            unit_id = str(row.get(unit_field, {}).get("value") or "").rsplit("/", 1)[-1]
            key = (unit_id, unit_label)
            collected[key] = max(amount, collected.get(key, 0.0))
        return collected

    def sorted_amounts(collected: dict[tuple[str, str], float]) -> list[dict[str, Any]]:
        return [
            {"amount": amount, "unit_id": unit_id, "unit_label": unit_label}
            for (unit_id, unit_label), amount in sorted(collected.items(), key=lambda item: item[1], reverse=True)
        ]

    grosses = collect_amounts("amount", "unit", "unitLabel")
    budgets = collect_amounts("budgetAmount", "budgetUnit", "budgetUnitLabel")
    production_facts: dict[str, list[str]] = {}
    if entity_id:
        try:
            production_facts = production_entity_facts(entity_id, timeout)
        except Exception:
            production_facts = {}
    return {
        "release_dates": release_dates,
        "filming_locations": locations,
        "box_office_grosses": sorted_amounts(grosses),
        "budgets": sorted_amounts(budgets),
        **production_facts,
    }


def format_release_date(value: str) -> str:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return value[:10]
    return f"{parsed.strftime('%B')} {parsed.day}, {parsed.year}"


def format_money(amount: float, unit_label: str) -> str:
    label = unit_label.lower()
    if label == "united states dollar":
        prefix = "$"
        suffix = ""
    elif label == "euro":
        prefix = "€"
        suffix = ""
    else:
        prefix = ""
        suffix = f" {unit_label}"
    if amount >= 1_000_000_000:
        number = f"{amount / 1_000_000_000:.2f}".rstrip("0").rstrip(".") + " billion"
    elif amount >= 1_000_000:
        number = f"{amount / 1_000_000:.1f}".rstrip("0").rstrip(".") + " million"
    else:
        number = f"{amount:,.0f}"
    return prefix + number + suffix


def film_facts_answer(title: str, facts: dict[str, Any], topics: set[str], fallback_year: Optional[int] = None) -> str:
    lines = [title]
    release_dates = facts.get("release_dates") or []
    if "release" in topics:
        if release_dates:
            lines.append("First known release: " + format_release_date(release_dates[0]))
        elif fallback_year:
            lines.append(f"Release year: {fallback_year}")
    if "filming_locations" in topics:
        locations = facts.get("filming_locations") or []
        if locations:
            lines.append("Filming locations: " + ", ".join(str(item) for item in locations[:6]))
        else:
            lines.append("Wikidata did not list filming locations for this title.")
    if "box_office" in topics:
        grosses = facts.get("box_office_grosses") or []
        if grosses:
            primary = grosses[0]
            lines.append(
                "Highest reported box-office gross: about "
                + format_money(float(primary["amount"]), str(primary["unit_label"]))
            )
            if len(grosses) > 1:
                lines.append("Wikidata has multiple regional/currency figures; treat this as an approximate gross.")
        else:
            lines.append("Wikidata did not have a box-office gross for this title.")
    if "budget" in topics:
        budgets = facts.get("budgets") or []
        if budgets:
            primary = budgets[0]
            lines.append("Reported production budget: about " + format_money(float(primary["amount"]), str(primary["unit_label"])))
        else:
            lines.append("Wikidata did not have a production budget for this title.")
    lines.append("Source: Wikidata")
    return "\n".join(lines)
