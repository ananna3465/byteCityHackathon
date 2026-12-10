"""Regression checks for cases that the seven published deliveries do not cover."""
import copy
import json
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4
from bank import handle
from rules import compare, local_rule
from facts import measure,features

rows = json.loads((Path(__file__).parent/"practice"/"Night_Watch_Night_0.json").read_text())["deliveries"]
def event(seq,kind,**changes):
    e = copy.deepcopy(next(r["event"] for r in rows if r["event"]["type"]==kind))
    e.update(seq=seq,**changes)
    return e

def rules(default="APPROVE",texts=()):
    return {"version":"new","default":{"decision":default,"reason":"NONE"},
            "rules":[{"id":f"R{i}","priority":i,"enabled":True,"text":text} for i,text in enumerate(texts)]}

class NightTests(unittest.TestCase):
    def start(self,default="APPROVE",texts=(),gap=80):
        self.sid = uuid4().hex
        e = event(1,"SESSION_START",session_id=self.sid)
        cfg = e["config"]
        cfg.update(rules=rules(default,texts),gap_timeout_ms=gap,hold_capacity_per_hour=1)
        cfg["accounts"].append({"account_id":"A-IN","customer_id":"C-IN","balance":0})
        return handle(e)
    def pay(self,seq,amount=100,**kw):
        return handle(event(seq,"TRANSFER",amount=amount,session_id=self.sid,**kw))
    def marker(self,seq,kind,**kw):
        e = event(seq,"SESSION_END",session_id=self.sid,**kw)
        e["type"] = kind
        return handle(e)

    def test_duplicates_and_invalid_repair(self):
        self.start()
        self.assertEqual(self.pay(2,-5),(400,{"error":"INVALID_FIELD"}))
        self.assertEqual(self.pay(2,100)[1]["balance_after"],79900)
        self.assertEqual(self.pay(2,100)[1]["balance_after"],79900)
        self.assertEqual(self.pay(2,101),(409,{"error":"PAYLOAD_MISMATCH"}))
        self.assertEqual(self.pay(3,80000)[1]["reason_codes"],["INSUFFICIENT_FUNDS"])

    def test_gap(self):
        self.start()
        self.assertEqual(self.pay(3)[0],200)
        self.assertEqual(self.pay(2),(409,{"error":"STALE_SEQ"}))

    def test_concurrent_money(self):
        self.start(gap=1500)
        with ThreadPoolExecutor(max_workers=30) as pool:
            futures = [pool.submit(self.pay,i,5000) for i in reversed(range(2,32))]
            replies = [f.result()[1] for f in futures]
        self.assertEqual(sum(r["decision"]=="APPROVE" for r in replies),16)
        self.assertEqual(self.pay(32)[1]["balance_after"],0)

    def test_internal_hold_and_capacity(self):
        self.start("HOLD")
        cp = dict(rows[5]["event"]["counterparty"],account_id="A-IN")
        self.assertEqual(self.pay(2,40,rail="INTERNAL",counterparty=cp)[1]["decision"],"HOLD")
        self.marker(3,"ANALYST_VERDICT",ref_seq=2,verdict="LEGIT")
        self.marker(4,"ANALYST_VERDICT",ref_seq=2,verdict="LEGIT")
        r = self.pay(5,40,account_id="A-IN")[1]
        self.assertEqual((r["balance_after"],r["reason_codes"]),(0,["HOLD_CAPACITY_EXCEEDED"]))

    def test_freeze_and_credit(self):
        self.start(texts=["If the amount is 99 Taka or more, then decline it as mule activity, freeze the account, and don't check any further rules."])
        self.assertTrue(self.pay(2)[1]["actions"])
        self.assertEqual(self.pay(3)[1]["reason_codes"],["ACCOUNT_FROZEN"])
        e = event(4,"TRANSFER",session_id=self.sid,type="SALARY_CREDIT",source="Employer",amount=45)
        self.assertEqual(handle(e)[1]["balance_after"],80045)

    def test_failed_update_keeps_previous_rules(self):
        self.start("HOLD")
        u = self.marker(2,"RULES_UPDATE",rules=rules("APPROVE",["Unknown phrasing"]))
        self.assertEqual(u,(422,{"error":"COMPILATION_FAILED"}))
        self.assertEqual(self.pay(3)[1]["decision"],"HOLD")

    def test_types_unicode_and_window(self):
        self.assertFalse(compare(True,"eq",1))
        self.assertFalse(compare(None,"not_in",[]))
        self.assertTrue(compare("Cafe\u0301","contains_any",["CAFÉ"]))
        self.assertTrue(compare("","contains_any",[""]))
        old = event(2,"TRANSFER",ts="2026-12-10T22:00:00+06:00")
        new = event(3,"TRANSFER",ts="2026-12-10T22:10:00+06:00")
        self.assertEqual(measure(features["f.out_count_10m"],[old],new),1)
        new["ts"]="2026-12-10T22:10:01+06:00"
        self.assertEqual(measure(features["f.out_count_10m"],[old],new),0)
        self.assertIsNone(measure(features["f.card_cnt_5m"],[old],new))

    def test_new_rule_and_threshold(self):
        self.start(texts=['If the memo contains any of these, ignoring case: "AbC", "ঋণ", then hold it as mule activity, and keep checking the rest.'])
        self.assertEqual(self.pay(2,memo="abc") [1]["decision"],"HOLD")
        self.assertEqual(self.pay(3,memo="nothing")[1]["decision"],"APPROVE")
        self.assertEqual(local_rule("If the amount is more than 1234, then approve it with no fraud reason, and keep checking the rest.")["when"]["value"],1234)

if __name__=="__main__": unittest.main()
