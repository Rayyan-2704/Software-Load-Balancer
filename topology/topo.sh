#!/usr/bin/env bash
# Routed topology: 2 routers, 3 subnets, built from Linux network namespaces.
#
#   Subnet A 10.10.1.0/24        Subnet B 10.10.2.0/24           Subnet C 10.10.3.0/24
#   client1 .10  client2 .11     lb .10 (Python)  hap .20        b1 .11  b2 .12  b3 .13  b4 .14
#        \   /                   (HAProxy)                           \   |   |   /
#        [swA]--eth0 R1 eth1--[swB]--eth0 R2 eth1--[swC]
#                 .1       .1          .2       .1
#
# Each namespace is one "host". swA/swB/swC are Linux bridges (layer-2 switches).
# Routing is static, exactly as in the proposal.
#
# usage: sudo topology/topo.sh up | down | status | routes | trace | ping | exec <ns> <cmd...>

set -u
NODES="client1 client2 r1 r2 lb hap b1 b2 b3 b4"

nsx() { local ns=$1; shift; ip netns exec "$ns" "$@"; }

# attach <ns> <ifname-inside-ns> <bridge> <ip/len> <root-side-name>
attach() {
    local ns=$1 ifn=$2 br=$3 addr=$4 peer=$5
    ip link add "$peer" type veth peer name "$ifn" netns "$ns"
    ip link set "$peer" master "$br"
    ip link set "$peer" up
    ip -n "$ns" addr add "$addr" dev "$ifn"
    ip -n "$ns" link set "$ifn" up
}

up() {
    if ip netns list | grep -q '^r1\b'; then
        echo "topology already exists (run '$0 down' first)"; return 1
    fi
    for n in $NODES; do
        ip netns add "$n"
        ip -n "$n" link set lo up
        nsx "$n" sysctl -qw net.ipv4.conf.all.accept_redirects=0
    done
    for sw in swA swB swC; do
        ip link add "$sw" type bridge
        ip link set "$sw" up
    done

    # subnet A
    attach client1 eth0 swA 10.10.1.10/24 pc1
    attach client2 eth0 swA 10.10.1.11/24 pc2
    attach r1      eth0 swA 10.10.1.1/24  pr1a
    # subnet B
    attach r1  eth1 swB 10.10.2.1/24  pr1b
    attach r2  eth0 swB 10.10.2.2/24  pr2b
    attach lb  eth0 swB 10.10.2.10/24 plb
    attach hap eth0 swB 10.10.2.20/24 phap
    # subnet C
    attach r2 eth1 swC 10.10.3.1/24  pr2c
    attach b1 eth0 swC 10.10.3.11/24 pb1
    attach b2 eth0 swC 10.10.3.12/24 pb2
    attach b3 eth0 swC 10.10.3.13/24 pb3
    attach b4 eth0 swC 10.10.3.14/24 pb4

    # extra source addresses on client1, used to demonstrate IP-hash stickiness
    for i in $(seq 1 64); do ip -n client1 addr add 10.10.1.$((100 + i))/24 dev eth0; done

    # routers forward packets
    for r in r1 r2; do
        nsx $r sysctl -qw net.ipv4.ip_forward=1
        nsx $r sysctl -qw net.ipv4.conf.all.send_redirects=0
    done

    # static routes (proposal, section e)
    ip -n client1 route add default via 10.10.1.1
    ip -n client2 route add default via 10.10.1.1
    ip -n r1  route add 10.10.3.0/24 via 10.10.2.2
    ip -n r2  route add 10.10.1.0/24 via 10.10.2.1
    for h in lb hap; do
        ip -n $h route add 10.10.1.0/24 via 10.10.2.1
        ip -n $h route add 10.10.3.0/24 via 10.10.2.2
    done
    for b in b1 b2 b3 b4; do ip -n $b route add default via 10.10.3.1; done

    # chains on R2 used by the impairment and fault-injection scripts
    for ch in IMPAIR FAULT; do
        nsx r2 iptables -N $ch
        nsx r2 iptables -I FORWARD 1 -j $ch
    done
    echo "topology is up"
}

down() {
    "$(dirname "$0")/impair.sh" clear >/dev/null 2>&1 || true
    for n in $NODES; do ip netns del "$n" 2>/dev/null; done
    for sw in swA swB swC; do ip link del "$sw" 2>/dev/null; done
    echo "topology removed"
}

status() {
    for n in $NODES; do
        echo "== $n"
        ip -n "$n" -4 -br addr show | grep -v '^lo'
    done
}

routes() {
    for n in client1 r1 r2 lb hap b1; do
        echo "== routing table of $n"
        ip -n "$n" route
    done
    echo "== forwarding: r1=$(nsx r1 sysctl -n net.ipv4.ip_forward) r2=$(nsx r2 sysctl -n net.ipv4.ip_forward)"
}

trace() {
    echo "== traceroute client1 -> backend1 (10.10.3.11)"
    nsx client1 traceroute -n -w 1 -q 1 10.10.3.11
    echo "== traceroute client1 -> load balancer (10.10.2.10)"
    nsx client1 traceroute -n -w 1 -q 1 10.10.2.10
    echo "== traceroute load balancer -> backend1 (10.10.3.11)"
    nsx lb traceroute -n -w 1 -q 1 10.10.3.11
}

pings() {
    local ok=1
    for pair in "client1 10.10.2.10" "client1 10.10.2.20" "client1 10.10.3.11" "client2 10.10.3.14" \
                "lb 10.10.3.11" "lb 10.10.1.10" "hap 10.10.3.12" "b1 10.10.1.10"; do
        set -- $pair
        if nsx "$1" ping -c1 -W1 -q "$2" >/dev/null 2>&1; then
            echo "ok    $1 -> $2"
        else
            echo "FAIL  $1 -> $2"; ok=0
        fi
    done
    [ $ok -eq 1 ]
}

case "${1:-}" in
    up) up ;;
    down) down ;;
    status) status ;;
    routes) routes ;;
    trace) trace ;;
    ping) pings ;;
    exec) shift; ns=$1; shift; nsx "$ns" "$@" ;;
    *) sed -n '2,15p' "$0"; exit 1 ;;
esac
