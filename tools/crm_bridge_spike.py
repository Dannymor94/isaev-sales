"""CRM-BRIDGE-01: isolated, synthetic-only contract probe; NOT runtime code.
No network, no production database, no Telegram operations.
"""
import datetime
import hashlib
import json
import re
import sqlite3

DIRECTIONS = ("tours", "consultations", "books", "yoga", "general")
STAGES = ("new", "working", "offered", "awaiting_payment", "deferred")
SCHEMA = """
CREATE TABLE person(id INTEGER PRIMARY KEY, workspace TEXT NOT NULL,
  username TEXT NOT NULL, name TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 0,
  permission TEXT NOT NULL DEFAULT 'unknown', UNIQUE(workspace,username));
CREATE TABLE lead(id INTEGER PRIMARY KEY, person_id INTEGER NOT NULL REFERENCES person(id),
  direction TEXT NOT NULL, product TEXT NOT NULL, stage TEXT NOT NULL,
  due TEXT, version INTEGER NOT NULL DEFAULT 0, UNIQUE(person_id,direction,product));
CREATE TABLE interaction(id INTEGER PRIMARY KEY, person_id INTEGER NOT NULL REFERENCES person(id),
  lead_id INTEGER NOT NULL REFERENCES lead(id), actor TEXT NOT NULL, outcome TEXT NOT NULL);
CREATE TABLE receipt(workspace TEXT NOT NULL, actor TEXT NOT NULL, request_id TEXT NOT NULL,
  digest TEXT NOT NULL, result TEXT NOT NULL, PRIMARY KEY(workspace,actor,request_id));
"""


def require_text(value, pattern):
    if not isinstance(value, str) or not re.fullmatch(pattern, value):
        raise ValueError("Invalid synthetic input")
    return value


class Spike:
    def __init__(self):
        self.db = sqlite3.connect(":memory:")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript(SCHEMA)

    @staticmethod
    def scope(principal):
        # Trusted context supplied by a synthetic harness, never by request JSON.
        workspace, actor, role = principal
        require_text(workspace, r"demo-[a-z]{1,20}")
        require_text(actor, r"demo-[a-z]{1,20}")
        if role != "supervisor":
            raise PermissionError("Supervisor only")
        return workspace, actor

    def read(self, principal, username):
        workspace, _ = self.scope(principal)
        username = require_text(username.lower().removeprefix("@") if isinstance(username, str) else username,
                                r"synthetic_[a-z0-9_]{3,30}")
        row = self.db.execute("SELECT id,name,version,permission FROM person WHERE workspace=? AND username=?",
                              (workspace, username)).fetchone()
        if not row:
            return None
        leads = self.db.execute("SELECT id,direction,product,stage,due,version FROM lead WHERE person_id=? ORDER BY id",
                                (row[0],)).fetchall()
        return dict(contact_id=row[0], name=row[1], version=row[2], permission=row[3],
                    deals=[dict(zip(("id","direction","product","stage","due","version"), x)) for x in leads])

    def record(self, principal, request):
        workspace, actor = self.scope(principal)
        fields = {"request_id", "username", "name", "direction", "product", "stage",
                  "outcome", "due", "expected_contact_version", "expected_deal_version"}
        if not isinstance(request, dict) or set(request) != fields:
            raise ValueError("Unknown or missing fields")
        req = dict(request)
        req["request_id"] = require_text(req["request_id"], r"demo-[a-z0-9-]{1,60}")
        req["username"] = require_text(req["username"].lower().removeprefix("@") if isinstance(req["username"], str) else req["username"],
                                       r"synthetic_[a-z0-9_]{3,30}")
        require_text(req["name"], r"Synthetic [A-Za-z0-9 ]{1,40}")
        require_text(req["product"], r"demo-[a-z0-9-]{1,40}")
        if req["direction"] not in DIRECTIONS or req["stage"] not in STAGES:
            raise ValueError("Invalid direction or stage")
        if req["outcome"] not in ("note", "interested", "question", "product_declined", "opt_out", "no_reply"):
            raise ValueError("Invalid outcome")
        if req["due"] is not None:
            require_text(req["due"], r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
            datetime.date.fromisoformat(req["due"])
        for key in ("expected_contact_version", "expected_deal_version"):
            if req[key] is not None and (type(req[key]) is not int or req[key] < 0):
                raise ValueError("Invalid version")
        digest = hashlib.sha256(json.dumps(req, sort_keys=True).encode()).hexdigest()
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            prior = self.db.execute("SELECT digest,result FROM receipt WHERE workspace=? AND actor=? AND request_id=?",
                                    (workspace,actor,req["request_id"])).fetchone()
            if prior:
                if prior[0] != digest:
                    raise ValueError("Idempotency conflict")
                return json.loads(prior[1])
            row = self.db.execute("SELECT id,name,version,permission FROM person WHERE workspace=? AND username=?",
                                  (workspace,req["username"])).fetchone()
            if row is None:
                if req["expected_contact_version"] is not None:
                    raise ValueError("Contact missing")
                pid = self.db.execute("INSERT INTO person(workspace,username,name) VALUES (?,?,?)",
                                      (workspace,req["username"],req["name"])).lastrowid
                cv, permission = 0, "unknown"
            else:
                pid, name, cv, permission = row
                if req["expected_contact_version"] != cv or name != req["name"]:
                    raise ValueError("Contact conflict: verify identity/version")
            if permission == "declined" and (req["outcome"] != "note" or req["due"] is not None):
                raise PermissionError("Contact refused")
            deal = self.db.execute("SELECT id,version,stage,due FROM lead WHERE person_id=? AND direction=? AND product=?",
                                   (pid,req["direction"],req["product"])).fetchone()
            if deal is None:
                if req["expected_deal_version"] is not None or permission == "declined":
                    raise ValueError("Deal missing or blocked")
                did = self.db.execute("INSERT INTO lead(person_id,direction,product,stage) VALUES (?,?,?,?)",
                                      (pid,req["direction"],req["product"],"new")).lastrowid
                dv, old_stage = 0, "new"
            else:
                did,dv,old_stage,_ = deal
                if req["expected_deal_version"] != dv:
                    raise ValueError("Stale deal")
            if permission == "declined" and req["stage"] != old_stage:
                raise PermissionError("Contact refused")
            if req["outcome"] == "opt_out":
                permission = "declined"
                self.db.execute("UPDATE lead SET due=NULL,version=version+1 WHERE person_id=? AND id<>?",
                                (pid,did))
            due = None if permission == "declined" else req["due"]
            self.db.execute("UPDATE person SET permission=?,version=version+1 WHERE id=?", (permission,pid))
            self.db.execute("UPDATE lead SET stage=?,due=?,version=version+1 WHERE id=?",
                            (req["stage"],due,did))
            eid = self.db.execute("INSERT INTO interaction(person_id,lead_id,actor,outcome) VALUES (?,?,?,?)",
                                  (pid,did,actor,req["outcome"])).lastrowid
            result = dict(contact_id=pid, deal_id=did, contact_version=cv+1, deal_version=dv+1,
                          interaction_id=eid, stage=req["stage"], permission=permission, due=due, request_id=req["request_id"])
            self.db.execute("INSERT INTO receipt VALUES (?,?,?,?,?)",
                            (workspace,actor,req["request_id"],digest,json.dumps(result)))
            return result
