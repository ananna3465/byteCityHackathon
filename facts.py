"""The published keyword table, computed over valid events in sequence order."""
from dataclasses import dataclass
from datetime import date, datetime
from functools import lru_cache

OUT = ("TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY")
IN = ("REMITTANCE_IN", "SALARY_CREDIT")
ACCOUNT, CUSTOMER, CARD, DEVICE, PAYEE = "account_id", "customer.id", "card_id", "device_id", "counterparty.account_id"

def field(event, path):
    for key in path.split("."):
        if not isinstance(event, dict):
            return None
        event = event.get(key)
    return event

@lru_cache(maxsize=8192)
def stamp(value):
    return datetime.fromisoformat(value)

@dataclass(frozen=True)
class Feature:
    types: tuple
    key: str
    window: int | None
    operation: str = "count"
    column: str = "amount"
    include: bool = False
    filter: str = ""

features = {}
def define(name, types, key, window=None, operation="count", column="amount", include=False, filter=""):
    features["f."+name] = Feature(tuple(types.split()) if isinstance(types, str) else types,
                                 key, window, operation, column, include, filter)

for n in (10,15,20,25,30,60):
    define(f"out_cnt_{n}m" if n == 60 else f"out_count_{n}m", OUT, ACCOUNT, n)
for n in (15,30,60,90):
    define(f"out_sum_{n}m", OUT, ACCOUNT, n, "sum")
define("out_sum_30m_inc", OUT, ACCOUNT, 30, "sum", include=True)
for n in (20,25,30,45,60):
    define(f"failed_25m" if n == 25 else f"failed_logins_{n}m", "LOGIN", CUSTOMER, n, filter="failed")
for name,n in [("card_30m",30),("card_cnt_5m",5),("card_count_10m",10),("card_txn_15m",15)]:
    define(name, "CARD_TXN", CARD, n)
define("small_card_10m", "CARD_TXN", CARD, 10, filter="small")
define("card_max_120m", "CARD_TXN", CARD, 120, "max", include=True)
define("card_max_30m", "CARD_TXN", CARD, 30, "max")
define("agents_90m", "MFS_CASHOUT", ACCOUNT, 90, "distinct", "agent_id", True)
define("bills_20m", "BILL_PAY", ACCOUNT, 20)
define("cash_count_60m", "MFS_CASHOUT", CUSTOMER, 60)
define("cash_max_45m", "MFS_CASHOUT", ACCOUNT, 45, "max")
define("cashouts_10m", "MFS_CASHOUT", ACCOUNT, 10)
for name,n,inc in [("cp_senders_30m",30,True),("payers_60m",60,False),("senders_15m",15,True),("senders_to_cp_60m",60,True)]:
    define(name, "TRANSFER", PAYEE, n, "distinct", ACCOUNT, inc)
define("cust_amt_60m", "TRANSFER LOGIN", CUSTOMER, 60, "sum")
define("dev_big_60m", "TRANSFER MFS_CASHOUT", DEVICE, 60, filter="big")
define("dev_fail_30m", "LOGIN", DEVICE, 30, filter="failed")
define("dev_people_60m", "LOGIN TRANSFER", DEVICE, 60, "distinct", CUSTOMER)
define("devices_60m", "LOGIN", CUSTOMER, 60, "distinct", DEVICE)
define("last_memo", "TRANSFER", ACCOUNT, operation="last", column="memo")
define("last_out_memo", "TRANSFER MFS_CASHOUT", ACCOUNT, operation="last", column="memo")
define("last_reset_method", "PASSWORD_RESET", CUSTOMER, operation="last", column="method")
define("new_device", "DEVICE_CHANGE", CUSTOMER, operation="last", column="new_device_id")
for suffix,types,key,condition in [
    ("sim_swap","SIM_SWAP",CUSTOMER,""),("device_change","DEVICE_CHANGE",CUSTOMER,""),
    ("reset","PASSWORD_RESET",CUSTOMER,""),("out",OUT,ACCOUNT,""),
    ("login","LOGIN",CUSTOMER,"success"),("fail","LOGIN",CUSTOMER,"failed")]:
    define("mins_since_"+suffix, types, key, operation="since", filter=condition)
define("out_new_sum_90m", "TRANSFER", ACCOUNT, 90, "sum", filter="new")
define("tr_max_60m", "TRANSFER", ACCOUNT, 60, "max")

def qualifies(row, condition):
    if condition == "failed": return row.get("success") is False
    if condition == "success": return row.get("success") is True
    if condition == "big": return row["amount"] >= 10000
    if condition == "small": return row["amount"] <= 100
    if condition == "new": return field(row,"counterparty.first_seen") is None
    return True

def measure(spec, history, event):
    key = field(event,spec.key)
    if key is None: return None
    now = stamp(event["ts"])
    rows = []
    values = []
    if spec.include: rows.append(event)
    from itertools import chain
    for row in chain(rows, reversed(history)):
        age = int((now - stamp(row["ts"])).total_seconds())
        if spec.window is not None and age > spec.window*60: break
        if row["type"] not in spec.types or field(row,spec.key) != key or not qualifies(row,spec.filter): continue
        if spec.operation == "since": return age//60
        if spec.operation == "last": return field(row,spec.column)
        yield_value = field(row,spec.column)
        if spec.operation == "count": yield_value = 1
        if yield_value is not None: values.append(yield_value)
    if spec.operation in ("since","last"): return None
    if spec.operation == "max": return max(values,default=None)
    if spec.operation == "distinct": return len(set(values))
    return sum(values)

def resolve(name, night, event):
    if name.startswith("event."): return field(event,name[6:])
    if name in features: return measure(features[name],night.history,event)
    customer, now = event["customer"], stamp(event["ts"])
    if name == "account.balance": return night.balance[event["account_id"]]
    if name == "txn.hour": return now.hour
    if name == "txn.geo_is_home": return event["geo"] == customer["home_geo"] if "geo" in event else None
    if name == "txn.amount_pct_of_monthly_avg": return event["amount"]*100//max(1,customer["avg_monthly_out"])
    if event["type"] != "TRANSFER": return None
    payee = event["counterparty"]
    if name == "counterparty.is_new": return payee["first_seen"] is None
    if name == "counterparty.confirmed_fraud": return payee["account_id"] in night.fraudsters
    if name == "counterparty.first_seen_days" and payee["first_seen"] is not None:
        return (now.date()-date.fromisoformat(payee["first_seen"])).days
    if name == "counterparty.mins_since_beneficiary_add":
        for row in reversed(night.history):
            if row["type"] == "BENEFICIARY_ADD" and row["customer"]["id"] == customer["id"] and row["beneficiary"]["account_id"] == payee["account_id"]:
                return int((now-stamp(row["ts"])).total_seconds())//60
    return None
