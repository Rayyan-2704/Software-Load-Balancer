# HAProxy reference configuration, equivalent to the Python load balancer:
#   - HTTP mode (L7), keep-alive on both legs, backend connections reused
#   - active health check GET /health, inter / fall / rise as the Python LB
#   - retries on another server when the connection fails or the answer is empty
#   - one thread, so HAProxy and the single-threaded Python event loop get the same CPU
# Placeholders in {BRACES} are filled by bench/infra.py.
global
    maxconn 8000
    nbthread 1
    stats socket {SOCK} mode 666 level admin

defaults
    mode http
    timeout connect 1s
    timeout client 60s
    timeout server 5s
    timeout check 1s
    timeout http-request 10s
    timeout http-keep-alive 60s
    retries {RETRIES}
    option redispatch 1
    retry-on conn-failure empty-response response-timeout

frontend fe_http
    bind 10.10.2.20:8081
    default_backend farm

backend farm
    balance {ALGO}
    {HASHTYPE}
    http-reuse always
    option httpchk
    http-check send meth GET uri /health ver HTTP/1.1 hdr Host haproxy
    http-check expect rstatus ^[23]
    default-server inter {INTER}ms fall {FALL} rise {RISE}
    server b1 10.10.3.11:8000 check
    server b2 10.10.3.12:8000 check
    server b3 10.10.3.13:8000 check
    server b4 10.10.3.14:8000 check

listen stats
    bind 10.10.2.20:8404
    stats enable
    stats uri /stats
    stats refresh 1s
