"""A tiny in-memory stand-in for the Supabase client.

It copies only the calls Balanse makes: table queries (select / eq / order / range, insert, update,
delete, upsert), the sign-in calls (sign up, confirm with an emailed code, sign in, reset the password,
sign out) and the account functions in sql/schema.sql (create_business, join_business, my_membership,
new_join_code, remove_member). It also copies the constraints the app relies on and the main security
rules: a signed-in person only sees their own business's stores, and staff cannot add, rename or delete
stores, change settings, delete products or remove sales records.

Several clients can share one FakeBackend, like several devices using one Supabase project.
It lets the Supabase code paths be tested without a real project. It is NOT a substitute for testing
against Supabase: the real rules are SQL in sql/schema.sql and only Supabase runs them.
"""
import itertools
import uuid
from types import SimpleNamespace

UNIQUE = {"products": ["store_id", "name"], "stores": ["business_id", "name"], "store_settings": ["store_id"], "alerts": ["product_id"],
          "inventory_records": ["product_id", "record_date"], "user_settings": ["id"]}
CHILDREN = ["sales_records", "inventory_records", "alerts", "price_records"]
OWNER_ONLY = {("stores", "insert"), ("stores", "update"), ("stores", "delete"), ("store_settings", "insert"), ("store_settings", "upsert"),
              ("store_settings", "update"), ("products", "delete"), ("sales_records", "delete"), ("inventory_records", "delete"),
              ("price_records", "delete")}
RLS_ERROR = "new row violates row-level security policy"


class FakeError(Exception):
    def __init__(self, message):
        super().__init__(message)
        self.message = message


class FakeBackend:
    """The shared "project": tables, accounts and the codes that would have been emailed."""

    def __init__(self, confirm_email: bool = True):
        self.tables, self.next_id = {}, 0
        self.users = {}            # email -> {"id", "password", "confirmed", "display_name"}
        self.outbox = {}           # email -> the latest 6-digit code "sent" by email
        self.refresh_tokens = {}   # refresh token -> email, for the tokens that are still valid
        self.confirm_email = confirm_email
        self._codes = itertools.count(481200)

    def send_code(self, email):
        self.outbox[email] = str(next(self._codes))[-6:]

    def member(self, user_id):
        return next((m for m in self.tables.get("members", []) if m["user_id"] == user_id), None)


class Query:
    def __init__(self, client, table):
        self.client, self.db, self.table = client, client.db, table
        self.action, self.payload, self.filters, self.orders, self.window, self.conflict = "select", None, [], [], None, None

    def select(self, _columns="*"):
        self.action = "select"
        return self

    def insert(self, payload):
        self.action, self.payload = "insert", payload
        return self

    def update(self, payload):
        self.action, self.payload = "update", payload
        return self

    def delete(self):
        self.action = "delete"
        return self

    def upsert(self, payload, on_conflict=None):
        self.action, self.payload, self.conflict = "upsert", payload, on_conflict
        return self

    def eq(self, column, value):
        self.filters.append((column, value))
        return self

    def order(self, column):
        self.orders.append(column)
        return self

    def range(self, start, end):
        self.window = (start, end)
        return self

    def _visible(self, row):
        """The row-level rules that matter for Balanse: each business sees only its own stores and members."""
        me = self.client.membership_row()
        if me is None:
            return self.client.user is None          # tests without sign-in see everything; signed in without a business: nothing
        if self.table in ("stores", "members"):
            return row.get("business_id") == me["business_id"]
        if self.table == "businesses":
            return row.get("id") == me["business_id"]
        return True

    def _match(self, row):
        return self._visible(row) and all(row.get(c) == v for c, v in self.filters)

    def _key(self, row, columns):
        return tuple(str(row.get(c)).lower() if c == "name" else row.get(c) for c in columns)

    def execute(self):
        me = self.client.membership_row()
        if me is not None and me["role"] != "owner" and (self.table, self.action) in OWNER_ONLY:
            raise FakeError(RLS_ERROR)
        rows = self.db.tables.setdefault(self.table, [])
        if self.action == "select":
            found = [dict(r) for r in rows if self._match(r)]
            for column in reversed(self.orders):
                found.sort(key=lambda r: (r.get(column) is None, r.get(column)))
            if self.window:
                found = found[self.window[0]:self.window[1] + 1]
            return SimpleNamespace(data=found)
        if self.action in ("insert", "upsert"):
            payload = self.payload if isinstance(self.payload, list) else [self.payload]
            out = []
            for item in payload:
                item = dict(item)
                if self.table == "stores" and "business_id" not in item and me is not None:
                    item["business_id"] = me["business_id"]          # the column default: the signed-in person's business
                columns = self.conflict.split(",") if self.conflict else UNIQUE.get(self.table)
                clash = next((r for r in rows if columns and self._key(r, columns) == self._key(item, columns)), None)
                if clash is not None and self.action == "insert":
                    raise FakeError(f"duplicate key value violates unique constraint on {self.table}")
                if self.table == "products" and (item.get("current_stock", 0) < 0 or item.get("lead_time_days", 0) < 0):
                    raise FakeError("new row violates check constraint")
                if clash is not None:
                    clash.update(item)
                    out.append(dict(clash))
                else:
                    if "id" not in item:
                        self.db.next_id += 1
                        item["id"] = self.db.next_id
                    rows.append(item)
                    out.append(dict(item))
            return SimpleNamespace(data=out)
        if self.action == "update":
            changed = [r for r in rows if self._match(r)]
            for r in changed:
                r.update(self.payload)
            return SimpleNamespace(data=[dict(r) for r in changed])
        if self.action == "delete":
            gone = [r for r in rows if self._match(r)]
            self.db.tables[self.table] = [r for r in rows if not self._match(r)]
            if self.table == "stores":
                store_ids = {r["id"] for r in gone}
                dropped = [r for r in self.db.tables.get("products", []) if r.get("store_id") in store_ids]
                self.db.tables["products"] = [r for r in self.db.tables.get("products", []) if r.get("store_id") not in store_ids]
                self.db.tables["store_settings"] = [r for r in self.db.tables.get("store_settings", []) if r.get("store_id") not in store_ids]
                ids = {r["id"] for r in dropped}
                for child in CHILDREN:
                    self.db.tables[child] = [r for r in self.db.tables.get(child, []) if r["product_id"] not in ids]
            if self.table == "products":
                ids = {r["id"] for r in gone}
                for child in CHILDREN:
                    self.db.tables[child] = [r for r in self.db.tables.get(child, []) if r["product_id"] not in ids]
            return SimpleNamespace(data=[dict(r) for r in gone])
        raise FakeError("unsupported")


class FakeAuth:
    """supabase.auth: email and password accounts, with 6-digit codes "emailed" into backend.outbox."""

    def __init__(self, client):
        self.client = client

    @property
    def db(self):
        return self.client.db

    def _start_session(self, email):
        """Log this client in and give it a fresh refresh token, like Supabase does after any sign-in."""
        self.client.user = self.db.users[email] | {"email": email}
        token = uuid.uuid4().hex[:12]
        self.db.refresh_tokens[token] = email
        self.client.refresh_token = token
        return SimpleNamespace(access_token="fake", refresh_token=token)

    def get_session(self):
        if self.client.user is None:
            return None
        return SimpleNamespace(access_token="fake", refresh_token=self.client.refresh_token)

    def refresh_session(self, refresh_token=None):
        """A refresh token works once: it is replaced by a new one. Unknown or used tokens are refused."""
        email = self.db.refresh_tokens.pop(refresh_token, None)
        if email is None:
            raise FakeError("Invalid Refresh Token: Refresh Token Not Found")
        session = self._start_session(email)
        return SimpleNamespace(user=SimpleNamespace(id=self.client.user["id"], email=email), session=session)

    def sign_up(self, credentials):
        email, password = credentials["email"].lower(), credentials["password"]
        if len(password) < 6:
            raise FakeError("Password should be at least 6 characters.")
        if email in self.db.users:
            # Supabase answers with a user that has no identities, so it does not reveal who has an account
            return SimpleNamespace(user=SimpleNamespace(id=self.db.users[email]["id"], email=email, identities=[]), session=None)
        name = credentials.get("options", {}).get("data", {}).get("display_name", "")
        self.db.users[email] = {"id": str(uuid.uuid4()), "password": password, "confirmed": not self.db.confirm_email, "display_name": name}
        user = SimpleNamespace(id=self.db.users[email]["id"], email=email, identities=[{"provider": "email"}])
        if self.db.confirm_email:
            self.db.send_code(email)
            return SimpleNamespace(user=user, session=None)
        return SimpleNamespace(user=user, session=self._start_session(email))

    def resend(self, params):
        email = params["email"].lower()
        if email in self.db.users and not self.db.users[email]["confirmed"]:
            self.db.send_code(email)

    def verify_otp(self, params):
        email, token = params["email"].lower(), params["token"]
        if email not in self.db.users or self.db.outbox.get(email) != token:
            raise FakeError("Token has expired or is invalid")
        self.db.outbox.pop(email)
        self.db.users[email]["confirmed"] = True
        session = self._start_session(email)
        return SimpleNamespace(user=SimpleNamespace(id=self.db.users[email]["id"], email=email), session=session)

    def sign_in_with_password(self, credentials):
        email = credentials["email"].lower()
        account = self.db.users.get(email)
        if account is None or account["password"] != credentials["password"]:
            raise FakeError("Invalid login credentials")
        if not account["confirmed"]:
            raise FakeError("Email not confirmed")
        session = self._start_session(email)
        return SimpleNamespace(user=SimpleNamespace(id=account["id"], email=email), session=session)

    def reset_password_for_email(self, email, options=None):
        if email.lower() in self.db.users:          # silent either way, as Supabase is
            self.db.send_code(email.lower())

    def update_user(self, attributes):
        if self.client.user is None:
            raise FakeError("Auth session missing!")
        account = self.db.users[self.client.user["email"]]
        if "password" in attributes:
            account["password"] = attributes["password"]
        return SimpleNamespace(user=SimpleNamespace(id=account["id"], email=self.client.user["email"]))

    def get_user(self):
        u = self.client.user
        return SimpleNamespace(user=SimpleNamespace(id=u["id"], email=u["email"]) if u else None)

    def sign_out(self, options=None):
        if self.client.user is not None and (options or {}).get("scope", "global") == "global":
            email = self.client.user["email"]          # Supabase's default scope ends every device's session
            self.db.refresh_tokens = {t: e for t, e in self.db.refresh_tokens.items() if e != email}
        elif self.client.user is not None:
            self.db.refresh_tokens.pop(self.client.refresh_token, None)
        self.client.user = None
        self.client.refresh_token = None


class RpcCall:
    def __init__(self, client, name, params):
        self.client, self.name, self.params = client, name, params or {}

    def execute(self):
        c, db = self.client, self.client.db
        if c.user is None:
            raise FakeError("Sign in first.")
        me = c.membership_row()
        members, businesses = db.tables.setdefault("members", []), db.tables.setdefault("businesses", [])
        if self.name in ("create_business", "join_business") and me is not None:
            raise FakeError("This account already belongs to a business.")
        if self.name == "create_business":
            if not (self.params.get("business_name") or "").strip():
                raise FakeError("Enter the business name.")
            db.next_id += 1
            biz = {"id": db.next_id, "name": self.params["business_name"].strip(), "join_code": uuid.uuid4().hex[:8].upper()}
            businesses.append(biz)
            members.append({"user_id": c.user["id"], "business_id": biz["id"], "role": "owner",
                            "display_name": self.params.get("display_name", ""), "email": c.user["email"], "created_at": len(members)})
            db.next_id += 1
            db.tables.setdefault("stores", []).append({"id": db.next_id, "name": "Main store", "business_id": biz["id"], "created_at": None})
            return SimpleNamespace(data={"business_id": biz["id"], "business_name": biz["name"], "role": "owner"})
        if self.name == "join_business":
            biz = next((b for b in businesses if b["join_code"] == str(self.params.get("code", "")).strip().upper()), None)
            if biz is None:   # like sql/schema.sql: returned, not raised, so the failed attempt is counted
                return SimpleNamespace(data={"error": "That join code is not right. Ask the owner for the current code."})
            members.append({"user_id": c.user["id"], "business_id": biz["id"], "role": "staff",
                            "display_name": self.params.get("display_name", ""), "email": c.user["email"], "created_at": len(members)})
            return SimpleNamespace(data={"business_id": biz["id"], "business_name": biz["name"], "role": "staff"})
        if self.name == "my_membership":
            if me is None:
                return SimpleNamespace(data=None)
            biz = next(b for b in businesses if b["id"] == me["business_id"])
            return SimpleNamespace(data={"business_id": biz["id"], "business_name": biz["name"], "role": me["role"],
                                         "display_name": me["display_name"], "email": me["email"],
                                         "join_code": biz["join_code"] if me["role"] == "owner" else None})
        if self.name == "new_join_code":
            if me is None or me["role"] != "owner":
                raise FakeError("Only the owner can change the join code.")
            biz = next(b for b in businesses if b["id"] == me["business_id"])
            biz["join_code"] = uuid.uuid4().hex[:8].upper()
            return SimpleNamespace(data=biz["join_code"])
        if self.name == "remove_member":
            if me is None or me["role"] != "owner":
                raise FakeError("Only the owner can remove people.")
            if self.params["member"] == c.user["id"]:
                raise FakeError("The owner cannot remove their own account.")
            db.tables["members"] = [m for m in members if not (m["user_id"] == self.params["member"] and m["business_id"] == me["business_id"]
                                                               and m["role"] == "staff")]
            return SimpleNamespace(data=None)
        raise FakeError(f"function {self.name} does not exist")


class FakeSupabase:
    """One client (one device's connection). Pass the same FakeBackend to several clients to share a project."""

    def __init__(self, backend: FakeBackend = None):
        self.db = backend or FakeBackend()
        self.user = None
        self.refresh_token = None
        self.auth = FakeAuth(self)

    def membership_row(self):
        return self.db.member(self.user["id"]) if self.user else None

    def table(self, name):
        return Query(self, name)

    def rpc(self, name, params=None):
        return RpcCall(self, name, params)

    # older tests read these directly
    @property
    def tables(self):
        return self.db.tables

    @property
    def next_id(self):
        return self.db.next_id


class BrokenSupabase:
    """Every call fails, like a dropped connection."""
    def table(self, name):
        raise FakeError("connection refused")
