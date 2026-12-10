"""Verify that an unfamiliar rule compiles AND behaves correctly on your deployed service."""
import copy
import json
import sys
from pathlib import Path
from urllib.request import urlopen, Request
from urllib.error import HTTPError
from uuid import uuid4

base = (sys.argv[1] if len(sys.argv)>1 else "http://127.0.0.1:8000").rstrip("/")
rows = json.loads((Path(__file__).parent/"practice"/"Night_Watch_Night_0.json").read_text())["deliveries"]
sid = "compiler-check-"+uuid4().hex

def send(event):
    event["session_id"] = sid
    req = Request(base+"/decide",data=json.dumps(event).encode(),headers={"Content-Type":"application/json"})
    try:
        with urlopen(req,timeout=8) as r: return json.load(r)
    except HTTPError as exc:
        raise SystemExit(f"Compiler check failed: HTTP {exc.code} {exc.read().decode()}. Check that the free edition is running and the rule wording is supported.")

start = copy.deepcopy(rows[0]["event"])
start["config"]["rules"]["rules"] = [{"id":"CHECK","priority":1,"enabled":True,
    "text":"Hold it for the analysts as mule activity when the Taka value of this payment is more than 900. Once that matches, don't check any further rules."}]
assert send(start)["decision"]=="ACK"
for seq,amount,expected in [(2,900,"APPROVE"),(3,901,"HOLD")]:
    event = copy.deepcopy(rows[5]["event"])
    event.update(seq=seq,amount=amount,ts=f"2026-12-10T23:20:0{seq}+06:00",received_at=f"2026-12-10T23:20:0{seq}+06:00")
    result = send(event)
    assert result["decision"]==expected and result["matched_rules"]==(["CHECK"] if seq==3 else []),result
print("Compiler check passed: 900 approved, 901 held.")
