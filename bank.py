from collections import Counter
from threading import Condition, Lock
from time import monotonic
from facts import IN, OUT
from rules import compile_set, CompileError, evaluate
from validation import validate, accounts, Invalid
import json

def reply(decision="ACK",reasons=None,matched=None):
    return {"decision":decision,"reason_codes":reasons or ["NONE"],"matched_rules":matched or [],"actions":[]}

class Night:
    def __init__(self, config):
        self.cv = Condition()
        self.next_seq = 1
        self.gap = config["gap_timeout_ms"]/1000
        self.capacity = config["hold_capacity_per_hour"]
        self.balance = {a["account_id"]:a["balance"] for a in config["accounts"]}
        self.history = []
        self.events = {}
        self.cache = {}
        self.pending = {}
        self.frozen = set()
        self.fraudsters = set()
        self.holds = {}
        self.used = Counter()
        self.rules = [],config["rules"]["default"]

    def credit_receiver(self,e):
        if e["type"]=="TRANSFER" and e["rail"]=="INTERNAL":
            self.balance[e["counterparty"]["account_id"]] += e["amount"]

    def verdict(self,e):
        ref = e["ref_seq"]
        source = self.events.get(ref)
        fraud = e["verdict"]=="FRAUD"
        if source and source["type"]=="TRANSFER" and fraud:
            self.fraudsters.add(source["counterparty"]["account_id"])
        hold = self.holds.pop(ref,None)
        if hold:
            if fraud: self.balance[hold["account_id"]] += hold["amount"]
            else: self.credit_receiver(hold)

    def money(self,e):
        a,amount = e["account_id"],e["amount"]
        if e["type"] in IN:
            self.balance[a] += amount
            result = reply("APPROVE")
            why = "Incoming funds were credited."
        elif a in self.frozen or self.balance[a]<amount:
            code = "ACCOUNT_FROZEN" if a in self.frozen else "INSUFFICIENT_FUNDS"
            result = reply("DECLINE",[code])
            why = "Account is frozen." if a in self.frozen else "Available funds are lower than the payment."
        else:
            decision,reasons,matched,freeze,facts = evaluate(self,e)
            hour = e["ts"][:13]
            if decision=="HOLD" and self.used[hour]>=self.capacity:
                decision,reasons = "APPROVE",["HOLD_CAPACITY_EXCEEDED"]
            result = reply(decision,reasons,matched)
            result["facts"] = facts
            if decision=="DECLINE" and freeze:
                self.frozen.add(a)
                result["actions"] = [{"type":"FREEZE","account_id":a}]
            if decision in ("HOLD","APPROVE"): self.balance[a] -= amount
            if decision=="APPROVE": self.credit_receiver(e)
            if decision=="HOLD":
                self.used[hour] += 1
                self.holds[e["seq"]] = e
            why = f"{decision} under {', '.join(matched) or 'the default rule'}. Reasons: {', '.join(reasons)}."
        result.update(balance_after=self.balance[a],explanation=why)
        return result

    def apply(self,e):
        kind = e["type"]
        if kind in IN+OUT: return 200,self.money(e)
        if kind in ("SESSION_START","RULES_UPDATE"):
            ruleset = e["config"]["rules"] if kind=="SESSION_START" else e["rules"]
            try: self.rules = compile_set(ruleset)
            except CompileError: return 422,{"error":"COMPILATION_FAILED"}
        if kind=="ANALYST_VERDICT": self.verdict(e)
        return 200,reply()

    def deliver(self,e):
        seq = e["seq"]
        signature = json.dumps(e,sort_keys=True,ensure_ascii=False,separators=(",",":"))
        with self.cv:
            if seq in self.cache:
                old,response = self.cache[seq]
                return response if old==signature else (409,{"error":"PAYLOAD_MISMATCH"})
            if seq < self.next_seq: return 409,{"error":"STALE_SEQ"}
            if seq in self.pending and signature!=self.pending[seq][0]:
                return 409,{"error":"PAYLOAD_MISMATCH"}
            accounts(e,self.balance)
            self.pending.setdefault(seq,(signature,e,monotonic()))
            while seq not in self.cache:
                smallest = min(self.pending)
                sig,event,arrival = self.pending[smallest]
                wait = arrival + self.gap - monotonic()
                if smallest != self.next_seq and wait > 0:
                    self.cv.wait(wait)
                    continue
                response = self.apply(event)
                self.cache[smallest] = sig,response
                self.events[smallest] = event
                self.history.append(event)
                self.next_seq = smallest+1
                del self.pending[smallest]
                self.cv.notify_all()
            return self.cache[seq][1]

nights = {}
registry = Lock()
def handle(e):
    try:
        validate(e)
        with registry:
            night = nights.get(e["session_id"])
            if night is None:
                if e["type"]!="SESSION_START": return 400,{"error":"UNKNOWN_SESSION"}
                night = nights[e["session_id"]] = Night(e["config"])
        return night.deliver(e)
    except Invalid as exc: return 400,{"error":str(exc)}
