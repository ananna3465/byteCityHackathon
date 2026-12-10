"""Send the official P-03 sample over HTTP and compare every graded field."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import sleep, monotonic
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4
import json
import sys

def main():
    base = (sys.argv[1] if len(sys.argv)>1 else "http://127.0.0.1:8000").rstrip("/")
    fixture = json.loads((Path(__file__).parent/"practice"/"Night_Watch_Night_0.json").read_text(encoding="utf8"))
    with urlopen(base+"/health",timeout=90) as r:
        assert r.status==200 and json.load(r)=={"status":"ok"}, "Health check failed"
    sid = "practice-"+uuid4().hex
    rows = {r["event"]["seq"]:r for r in fixture["deliveries"]}
    for row in rows.values(): row["event"]["session_id"] = sid
    def send(seq):
        row = rows[seq]
        req = Request(base+"/decide",data=json.dumps(row["event"]).encode(),headers={"Content-Type":"application/json"})
        start = monotonic()
        try: response = urlopen(req,timeout=8)
        except HTTPError as error: response = error
        with response:
            body = json.load(response)
            assert response.status==row["status"], (seq,response.status,body)
        assert monotonic()-start < 8, (seq,"exceeded deadline")
        expected = row["body"]
        for key in expected:
            if key=="explanation": assert isinstance(body.get(key),str) and body[key].strip(), (seq,key)
            else: assert body.get(key)==expected[key], (seq,key,expected[key],body)
        print(f"PASS seq {seq}: {row['event']['type']} -> {body['decision']}",flush=True)
    order = fixture["waves"][0]["order"]
    for seq in rows:
        if seq == min(order):
            with ThreadPoolExecutor(max_workers=len(order)) as pool:
                futures = []
                for i in order:
                    futures.append(pool.submit(send,i))
                    sleep(.04)
                for future in futures: future.result()
        elif seq not in order: send(seq)
    print(f"{len(rows)}/{len(rows)} practice deliveries passed.")
if __name__ == "__main__": main()
