import json
import os
from http import HTTPStatus
from socketserver import ThreadingMixIn
from wsgiref.simple_server import WSGIServer, WSGIRequestHandler, make_server
from bank import handle

def app(env,start_response):
    path,method = env["PATH_INFO"], env["REQUEST_METHOD"]
    if method=="GET" and path in ("/","/health"):
        status,body = 200,{"status":"ok"}
    elif (path,method)==("/decide","POST"):
        def reject(value): raise ValueError(value)
        try:
            n = int(env.get("CONTENT_LENGTH") or 0)
            event = json.loads(env["wsgi.input"].read(n),parse_constant=reject)
        except (ValueError,UnicodeDecodeError):
            status,body = 400,{"error":"MALFORMED_JSON"}
        else: status,body = handle(event)
    else: status,body = 404,{"error":"NOT_FOUND"}
    raw = json.dumps(body,ensure_ascii=False).encode()
    start_response(f"{status} {HTTPStatus(status).phrase}",[("Content-Type","application/json"),("Content-Length",str(len(raw)))])
    return [raw]

class ThreadedServer(ThreadingMixIn, WSGIServer):
    daemon_threads = True
    request_queue_size = 128

if __name__ == "__main__":
    port = int(os.environ.get("PORT","8000"))
    print(f"Night Watch ready at http://127.0.0.1:{port}/health",flush=True)
    with make_server("127.0.0.1",port,app,ThreadedServer,WSGIRequestHandler) as server:
        server.serve_forever()
