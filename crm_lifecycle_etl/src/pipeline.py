from __future__ import annotations

import argparse
import csv
import json
import re
import sqlite3
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Iterable


TODAY = date(2026, 11, 16)
TEAMS = (
    "Inside Sales",
    "Enterprise Sales",
    "Customer Success (Onboarding)",
    "Service",
    "Renewals",
    "Win-back",
    "Account Management",
    "Marketing Nurture",
    "Reactivation",
)

ACTIVITY_WEIGHTS = {
    "web_visit": 2,
    "email_open": 3,
    "form_submit": 8,
    "call": 10,
    "meeting": 15,
    "demo_request": 20,
}

COUNTRY_MAP = {
    "usa": "US",
    "united states": "US",
    "us": "US",
    "uk": "UK",
    "united kingdom": "UK",
    "india": "IN",
    "in": "IN",
    "germany": "DE",
    "uae": "AE",
}


def parse_date(value: str) -> date | None:
    value = (value or "").strip()
    if not value:
        return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%b-%Y", "%d-%B-%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            pass
    return None


def clean_email(value: str) -> str | None:
    email = (value or "").strip().lower()
    return email if re.fullmatch(r"[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-z0-9-]+(?:\.[a-z0-9-]+)+", email) else None


def clean_phone(value: str) -> str | None:
    digits = re.sub(r"\D", "", value or "")
    if digits.startswith("91") and len(digits) == 12:
        digits = "+" + digits
    elif 7 <= len(digits) <= 15:
        digits = "+" + digits
    else:
        return None
    return digits


def clean_amount(value: str) -> float | None:
    text = (value or "").strip().replace("$", "").replace(",", "").strip()
    if not text:
        return None
    try:
        amount = float(text)
        return amount if amount >= 0 else None
    except ValueError:
        return None


def clean_country(value: str) -> str | None:
    text = " ".join((value or "").strip().lower().split())
    if not text:
        return None
    return COUNTRY_MAP.get(text, text.upper())


def clean_status(value: str) -> str:
    text = (value or "").strip().lower()
    return text.title() if text else "Unknown"


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: Path, fieldnames: list[str], rows: Iterable[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def transform_leads(rows: list[dict[str, str]], today: date) -> tuple[list[dict], list[dict], dict[str, str], dict[str, str]]:
    clean, rejects = [], []
    email_to_canonical: dict[str, str] = {}
    id_to_canonical: dict[str, str] = {}

    for row in rows:
        lead_id = (row.get("lead_id") or "").strip()
        email = clean_email(row.get("email") or "")
        if not lead_id:
            rejects.append({"record_type": "lead", "record_id": "", "lead_id": "", "reason": "missing lead_id", "source_row": json.dumps(row)})
            continue

        if not email:
            rejects.append({"record_type": "lead", "record_id": lead_id, "lead_id": lead_id, "reason": "missing or invalid email", "source_row": json.dumps(row)})
            continue

        canonical = email_to_canonical.setdefault(email, lead_id)
        id_to_canonical[lead_id] = canonical

        created = parse_date(row.get("created_date") or "")
        if created is None:
            rejects.append({"record_type": "lead", "record_id": lead_id, "lead_id": lead_id, "reason": "invalid created_date", "source_row": json.dumps(row)})
            continue

        country = clean_country(row.get("country") or "")
        if country is None:
            rejects.append({"record_type": "lead", "record_id": lead_id, "lead_id": lead_id, "reason": "missing country", "source_row": json.dumps(row)})
            continue

        clean.append({
            "lead_id": canonical,
            "source_lead_id": lead_id,
            "first_name": (row.get("first_name") or "").strip(),
            "last_name": (row.get("last_name") or "").strip(),
            "email": email,
            "phone": clean_phone(row.get("phone") or ""),
            "company": (row.get("company") or "").strip(),
            "company_size": int(row["company_size"]) if (row.get("company_size") or "").strip().isdigit() else None,
            "industry": (row.get("industry") or "").strip(),
            "country": country,
            "source": (row.get("source") or "").strip(),
            "lead_status": clean_status(row.get("lead_status") or ""),
            "created_date": created.isoformat(),
            "owner": (row.get("owner") or "").strip() or None,
        })

    # Collapse duplicate-email rows into canonical rows, retaining the earliest record.
    by_id: dict[str, dict] = {}
    for row in clean:
        canonical = row["lead_id"]
        if canonical not in by_id:
            by_id[canonical] = row
    collapsed = list(by_id.values())
    return collapsed, rejects, id_to_canonical, email_to_canonical


def canonicalize_leads(rows: list[dict], id_to_canonical: dict[str, str]) -> list[dict]:
    canonical = {}
    for row in rows:
        rid = id_to_canonical.get(row["lead_id"], row["lead_id"])
        canonical.setdefault(rid, row)
    return list(canonical.values())


def transform_children(rows: list[dict], lead_ids: set[str], id_to_canonical: dict[str, str],
                       record_type: str, id_field: str, date_field: str, today: date,
                       extra_cleaner=None) -> tuple[list[dict], list[dict]]:
    clean, rejects = [], []
    seen_ids = set()
    for row in rows:
        record_id = (row.get(id_field) or "").strip()
        raw_lead_id = (row.get("lead_id") or "").strip()
        lead_id = id_to_canonical.get(raw_lead_id, raw_lead_id)
        if not record_id:
            rejects.append({"record_type": record_type, "record_id": "", "lead_id": lead_id, "reason": f"missing {id_field}", "source_row": json.dumps(row)})
            continue
        if record_id in seen_ids:
            rejects.append({"record_type": record_type, "record_id": record_id, "lead_id": lead_id, "reason": f"duplicate {id_field}", "source_row": json.dumps(row)})
            continue
        seen_ids.add(record_id)
        if lead_id not in lead_ids:
            rejects.append({"record_type": record_type, "record_id": record_id, "lead_id": raw_lead_id, "reason": "orphan or quarantined lead reference", "source_row": json.dumps(row)})
            continue
        parsed_date = parse_date(row.get(date_field) or "")
        if parsed_date is None:
            rejects.append({"record_type": record_type, "record_id": record_id, "lead_id": lead_id, "reason": f"invalid {date_field}", "source_row": json.dumps(row)})
            continue
        if record_type == "activity" and parsed_date > today:
            rejects.append({"record_type": record_type, "record_id": record_id, "lead_id": lead_id, "reason": "future activity_date", "source_row": json.dumps(row)})
            continue

        item = {"lead_id": lead_id, id_field: record_id}
        if date_field:
            item[date_field] = parsed_date.isoformat()
        if extra_cleaner:
            item.update(extra_cleaner(row))
        clean.append(item)
    return clean, rejects


def score_activities(activities: list[dict]) -> tuple[dict[str, int], dict[str, int]]:
    scores = defaultdict(int)
    counts = defaultdict(int)
    for activity in activities:
        activity_type = (activity.get("activity_type") or "").strip().lower()
        points = ACTIVITY_WEIGHTS.get(activity_type, 0)
        scores[activity["lead_id"]] += points
        counts[activity["lead_id"]] += 1
    return dict(scores), dict(counts)


def classify_and_route(leads: list[dict], activities: list[dict], opportunities: list[dict],
                       orders: list[dict], tickets: list[dict], today: date) -> list[dict]:
    opp_by_lead = defaultdict(list)
    order_by_lead = defaultdict(list)
    ticket_by_lead = defaultdict(list)
    for opp in opportunities:
        opp_by_lead[opp["lead_id"]].append(opp)
    for order in orders:
        order_by_lead[order["lead_id"]].append(order)
    for ticket in tickets:
        ticket_by_lead[ticket["lead_id"]].append(ticket)

    scores, _ = score_activities(activities)
    routes = []
    for lead in leads:
        lead_id = lead["lead_id"]
        score = min(scores.get(lead_id, 0), 100)
        opps = opp_by_lead.get(lead_id, [])
        customer_orders = order_by_lead.get(lead_id, [])
        lead_tickets = ticket_by_lead.get(lead_id, [])
        open_tickets = [t for t in lead_tickets if t["status"] not in ("Closed",)]
        escalated = any(t["status"] == "Escalated" or t["severity"] == "High" for t in open_tickets)

        stage = "Dormant"
        team = "Marketing Nurture"
        priority = "P4"
        reason = "No recent intent or active commercial record"

        open_ticket = any(t["status"] in ("Open", "Pending", "Escalated") for t in lead_tickets)
        if open_ticket and escalated:
            stage, team, priority = "Service", "Service", "P1"
            reason = "Open escalated or high-severity support ticket"
        elif open_ticket:
            stage, team, priority = "Service", "Service", "P2"
            reason = "Open support ticket"
        elif customer_orders:
            active_ends = [date.fromisoformat(o["contract_end_date"]) for o in customer_orders]
            latest_end = max(active_ends)
            if latest_end < today:
                if (today - latest_end).days <= 365:
                    stage, team, priority = "Win-back", "Win-back", "P2"
                    reason = f"Customer contract expired on {latest_end.isoformat()}"
                else:
                    stage, team, priority = "Dormant", "Reactivation", "P4"
                    reason = f"Customer contract expired over 365 days ago ({latest_end.isoformat()})"
            elif latest_end <= today + timedelta(days=90):
                stage, team, priority = "Renewal", "Renewals", "P1"
                reason = f"Contract renews within 90 days on {latest_end.isoformat()}"
            elif latest_end <= today + timedelta(days=180):
                stage, team, priority = "Customer - Active", "Account Management", "P3"
                reason = f"Active customer; contract ends on {latest_end.isoformat()}"
            else:
                stage, team, priority = "Customer - Active", "Account Management", "P3"
                reason = f"Active customer; contract ends on {latest_end.isoformat()}"
        else:
            open_opps = [o for o in opps if o["stage"] not in ("Closed Won", "Closed Lost")]
            open_opp_amount = max((o["amount"] or 0 for o in open_opps), default=0)
            closed_won = any(o["stage"] == "Closed Won" for o in opps)
            closed_lost = any(o["stage"] == "Closed Lost" for o in opps)
            enterprise = (lead["company_size"] or 0) >= 1000 or open_opp_amount >= 50000
            if closed_won:
                stage, team, priority = "Customer - Onboarding", "Customer Success (Onboarding)", "P2"
                reason = "Closed-won opportunity is awaiting an order/onboarding"
            elif open_opps:
                stage, team, priority = "Opportunity", ("Enterprise Sales" if enterprise else "Inside Sales"), "P2"
                reason = ("Enterprise opportunity" if enterprise else "Open sales opportunity")
            elif score >= 60 or lead["lead_status"] in ("Qualified", "Converted"):
                stage, team, priority = "SQL", ("Enterprise Sales" if enterprise else "Inside Sales"), "P2"
                reason = f"Lead score is {score} or lead status is qualified/converted"
            elif score >= 30:
                stage, team, priority = "MQL", "Marketing Nurture", "P3"
                reason = f"Lead score is {score}"
            elif closed_lost or lead["lead_status"] == "Lost":
                stage, team, priority = "Lost", "Reactivation", "P4"
                reason = "Closed-lost opportunity or Lost lead status"
            elif lead["lead_status"] == "Disqualified":
                stage, team, priority = "Dormant", "Reactivation", "P4"
                reason = "Lead is disqualified"

        routes.append({
            "lead_id": lead_id,
            "lead_score": score,
            "lifecycle_stage": stage,
            "team": team,
            "priority": priority,
            "reason": reason,
            "routing_date": today.isoformat(),
        })
    return routes


def create_schema(connection: sqlite3.Connection) -> None:
    connection.executescript("""
        PRAGMA foreign_keys = ON;
        CREATE TABLE IF NOT EXISTS leads (
            lead_id TEXT PRIMARY KEY, first_name TEXT, last_name TEXT, email TEXT NOT NULL,
            phone TEXT, company TEXT, company_size INTEGER, industry TEXT, country TEXT,
            source TEXT, lead_status TEXT, created_date TEXT, owner TEXT
        );
        CREATE TABLE IF NOT EXISTS activities (
            activity_id TEXT PRIMARY KEY, lead_id TEXT NOT NULL,
            activity_type TEXT, activity_date TEXT,
            FOREIGN KEY (lead_id) REFERENCES leads(lead_id)
        );
        CREATE TABLE IF NOT EXISTS opportunities (
            opp_id TEXT PRIMARY KEY, lead_id TEXT NOT NULL, stage TEXT,
            amount REAL, close_date TEXT,
            FOREIGN KEY (lead_id) REFERENCES leads(lead_id)
        );
        CREATE TABLE IF NOT EXISTS orders (
            order_id TEXT PRIMARY KEY, lead_id TEXT NOT NULL, order_date TEXT,
            amount REAL, contract_end_date TEXT,
            FOREIGN KEY (lead_id) REFERENCES leads(lead_id)
        );
        CREATE TABLE IF NOT EXISTS tickets (
            ticket_id TEXT PRIMARY KEY, lead_id TEXT NOT NULL, opened_date TEXT,
            status TEXT, severity TEXT,
            FOREIGN KEY (lead_id) REFERENCES leads(lead_id)
        );
        CREATE TABLE IF NOT EXISTS routes (
            lead_id TEXT PRIMARY KEY, lead_score INTEGER, lifecycle_stage TEXT,
            team TEXT, priority TEXT, reason TEXT, routing_date TEXT,
            FOREIGN KEY (lead_id) REFERENCES leads(lead_id)
        );
        CREATE TABLE IF NOT EXISTS rejects (
            record_type TEXT, record_id TEXT, lead_id TEXT, reason TEXT, source_row TEXT,
            PRIMARY KEY (record_type, record_id, reason)
        );
    """)


def replace_rows(connection: sqlite3.Connection, table: str, rows: list[dict], columns: list[str]) -> None:
    if not rows:
        connection.execute(f"DELETE FROM {table}")
        return
    connection.execute(f"DELETE FROM {table}")
    placeholders = ",".join("?" for _ in columns)
    connection.executemany(
        f"INSERT INTO {table} ({','.join(columns)}) VALUES ({placeholders})",
        [tuple(row.get(column) for column in columns) for row in rows],
    )


def run_pipeline(raw_dir: Path, database: Path, output_dir: Path, today: date) -> dict:
    leads_raw = read_csv(raw_dir / "leads.csv")
    leads, lead_rejects, id_map, _ = transform_leads(leads_raw, today)
    lead_ids = {row["lead_id"] for row in leads}

    activity_raw = read_csv(raw_dir / "activities.csv")
    activities, activity_rejects = transform_children(
        activity_raw, lead_ids, id_map, "activity", "activity_id", "activity_date", today,
        lambda r: {"activity_type": (r.get("activity_type") or "").strip().lower()}
    )

    opp_raw = read_csv(raw_dir / "opportunities.csv")
    def clean_opp(row):
        return {
            "stage": (row.get("stage") or "").strip(),
            "amount": clean_amount(row.get("amount") or ""),
            "close_date": (parse_date(row.get("close_date") or "") or "").isoformat() if parse_date(row.get("close_date") or "") else None,
        }
    opportunities, opp_rejects = transform_children(
        opp_raw, lead_ids, id_map, "opportunity", "opp_id", "close_date", today, clean_opp
    )

    order_raw = read_csv(raw_dir / "orders.csv")
    def clean_order(row):
        return {
            "order_date": (parse_date(row.get("order_date") or "") or "").isoformat() if parse_date(row.get("order_date") or "") else None,
            "amount": clean_amount(row.get("amount") or ""),
            "contract_end_date": (parse_date(row.get("contract_end_date") or "") or "").isoformat() if parse_date(row.get("contract_end_date") or "") else None,
        }
    orders, order_rejects = transform_children(
        order_raw, lead_ids, id_map, "order", "order_id", "order_date", today, clean_order
    )

    ticket_raw = read_csv(raw_dir / "tickets.csv")
    def clean_ticket(row):
        return {
            "status": clean_status(row.get("status") or ""),
            "severity": clean_status(row.get("severity") or ""),
        }
    tickets, ticket_rejects = transform_children(
        ticket_raw, lead_ids, id_map, "ticket", "ticket_id", "opened_date", today, clean_ticket
    )

    routes = classify_and_route(leads, activities, opportunities, orders, tickets, today)

    rejects = lead_rejects + activity_rejects + opp_rejects + order_rejects + ticket_rejects
    database.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(database)
    try:
        create_schema(connection)
        with connection:
            for table in ("routes", "activities", "opportunities", "orders", "tickets", "rejects"):
                connection.execute(f"DELETE FROM {table}")
            replace_rows(connection, "leads", leads, ["lead_id", "first_name", "last_name", "email", "phone", "company", "company_size", "industry", "country", "source", "lead_status", "created_date", "owner"])
            replace_rows(connection, "activities", activities, ["activity_id", "lead_id", "activity_type", "activity_date"])
            replace_rows(connection, "opportunities", opportunities, ["opp_id", "lead_id", "stage", "amount", "close_date"])
            replace_rows(connection, "orders", orders, ["order_id", "lead_id", "order_date", "amount", "contract_end_date"])
            replace_rows(connection, "tickets", tickets, ["ticket_id", "lead_id", "opened_date", "status", "severity"])
            replace_rows(connection, "routes", routes, ["lead_id", "lead_score", "lifecycle_stage", "team", "priority", "reason", "routing_date"])
            replace_rows(connection, "rejects", rejects, ["record_type", "record_id", "lead_id", "reason", "source_row"])
    finally:
        connection.close()

    output_dir.mkdir(parents=True, exist_ok=True)
    queue_fields = ["lead_id", "lead_score", "lifecycle_stage", "team", "priority", "reason", "routing_date"]
    for team in TEAMS:
        filename = re.sub(r"[^a-z0-9]+", "_", team.lower()).strip("_") + ".csv"
        write_csv(output_dir / filename, queue_fields, [r for r in routes if r["team"] == team])
    write_csv(output_dir / "rejects.csv", ["record_type", "record_id", "lead_id", "reason", "source_row"], rejects)

    counts = {
        "lead_input": len(leads_raw), "lead_clean": len(leads), "lead_rejected": len(lead_rejects),
        "activity_clean": len(activities), "activity_rejected": len(activity_rejects),
        "opportunity_clean": len(opportunities), "opportunity_rejected": len(opp_rejects),
        "order_clean": len(orders), "order_rejected": len(order_rejects),
        "ticket_clean": len(tickets), "ticket_rejected": len(ticket_rejects),
        "routes": len(routes), "total_rejected": len(rejects),
    }
    print(json.dumps(counts, sort_keys=True))
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description="CRM lifecycle ETL")
    parser.add_argument("--raw-dir", type=Path, default=Path("data/raw"))
    parser.add_argument("--database", type=Path, default=Path("data/crm.db"))
    parser.add_argument("--output-dir", type=Path, default=Path("output"))
    parser.add_argument("--today", type=parse_date, default=TODAY)
    args = parser.parse_args()
    run_pipeline(args.raw_dir, args.database, args.output_dir, args.today)


if __name__ == "__main__":
    main()
