#!/usr/bin/env python3
"""Runs INSIDE namespace client1: sends HTTP requests from many source IPs and reports which
backend answered (X-Backend header).  usage: src_client.py HOST PORT N_REQ IP [IP ...]
Prints JSON {source_ip: {backend: count}}."""
import json
import socket
import sys

host, port, n = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
out = {}
for ip in sys.argv[4:]:
    counts = {}
    s = socket.socket()
    s.settimeout(5)
    s.bind((ip, 0))
    try:
        s.connect((host, port))
        buf = b""
        for _ in range(n):
            s.sendall(b"GET /?delay=0 HTTP/1.1\r\nHost: t\r\n\r\n")
            while b"\r\n\r\n" not in buf:
                buf += s.recv(65536)
            head, _, rest = buf.partition(b"\r\n\r\n")
            length = 0
            backend = "?"
            for line in head.split(b"\r\n")[1:]:
                k, _, v = line.partition(b":")
                if k.lower() == b"content-length":
                    length = int(v)
                elif k.lower() == b"x-backend":
                    backend = v.strip().decode()
            while len(rest) < length:
                rest += s.recv(65536)
            buf = rest[length:]
            counts[backend] = counts.get(backend, 0) + 1
    except OSError as e:
        counts["error:" + type(e).__name__] = counts.get("error", 0) + 1
    finally:
        s.close()
    out[ip] = counts
print(json.dumps(out))
