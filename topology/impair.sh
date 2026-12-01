#!/usr/bin/env bash
# Network impairments on R2's backend-facing link (subnet C), as in the proposal.
#
#   impair.sh set <added_rtt_ms> [loss_pct_per_direction] [rate_mbit]
#   impair.sh clear
#   impair.sh show
#   impair.sh mode          # prints which mechanism is in use
#
# The link between R2 and subnet C is impaired in BOTH directions:
#   R2 -> backends : egress qdisc of  r2:eth1
#   backends -> R2 : egress qdisc of  pr2c   (the bridge-side end of the same veth)
# so "added RTT = X ms" means X/2 ms of delay in each direction.
#
# Mechanism
#   netem  : tc qdisc ... netem delay/loss   (+ tbf for a rate limit)   [normal Linux kernels]
#   shim   : tc tbf for the rate limit, iptables "statistic" for random loss and
#            the NFQUEUE-based userspace delay in topology/nfdelay for the delay.
#            Used only when the kernel has no sch_netem (e.g. the cloud sandbox
#            this project was developed in). Same effect on packets, see the report.

set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
RUN=/tmp/lbproj
mkdir -p "$RUN"
R2IF=eth1          # inside namespace r2
ROOTIF=pr2c        # in the root namespace
FORCE="${IMPAIR_MODE:-auto}"   # auto | netem | shim

have_netem() {
    ip netns exec r2 tc qdisc replace dev $R2IF root netem delay 0ms 2>/dev/null
    local rc=$?
    ip netns exec r2 tc qdisc del dev $R2IF root 2>/dev/null
    return $rc
}

mode() {
    case "$FORCE" in
        netem|shim) echo "$FORCE"; return ;;
    esac
    if have_netem; then echo netem; else echo shim; fi
}

tc_netem() {   # tc_netem <ns|-> <dev> <delay_ms> <loss> <rate>
    local ns=$1 dev=$2 d=$3 loss=$4 rate=$5
    local run=(tc)
    [ "$ns" != "-" ] && run=(ip netns exec "$ns" tc)
    "${run[@]}" qdisc del dev "$dev" root 2>/dev/null
    local args="delay ${d}ms"
    [ "$loss" != "0" ] && args="$args loss ${loss}%"
    if [ "$rate" != "0" ]; then
        "${run[@]}" qdisc add dev "$dev" root handle 1: netem $args limit 100000
        "${run[@]}" qdisc add dev "$dev" parent 1:1 handle 10: tbf rate ${rate}mbit burst 128kbit latency 400ms
    else
        "${run[@]}" qdisc add dev "$dev" root netem $args limit 100000
    fi
}

tc_tbf() {     # tc_tbf <ns|-> <dev> <rate>
    local ns=$1 dev=$2 rate=$3
    local run=(tc)
    [ "$ns" != "-" ] && run=(ip netns exec "$ns" tc)
    "${run[@]}" qdisc del dev "$dev" root 2>/dev/null
    [ "$rate" != "0" ] && "${run[@]}" qdisc add dev "$dev" root tbf rate ${rate}mbit burst 128kbit latency 400ms
}

clear_all() {
    ip netns exec r2 tc qdisc del dev $R2IF root 2>/dev/null
    tc qdisc del dev $ROOTIF root 2>/dev/null
    if [ -f $RUN/nfdelay.pid ]; then
        kill "$(cat $RUN/nfdelay.pid)" 2>/dev/null
        rm -f $RUN/nfdelay.pid
    fi
    ip netns exec r2 iptables -F IMPAIR 2>/dev/null
    echo "impairments cleared"
}

set_all() {
    local rtt=$1 loss=${2:-0} rate=${3:-0}
    local half
    half=$(awk "BEGIN{printf \"%.3f\", $rtt/2}")
    clear_all >/dev/null
    local m
    m=$(mode)
    if [ "$m" = "netem" ]; then
        tc_netem r2 $R2IF "$half" "$loss" "$rate"
        tc_netem -  $ROOTIF "$half" "$loss" "$rate"
    else
        tc_tbf r2 $R2IF "$rate"
        tc_tbf -  $ROOTIF "$rate"
        if [ "$loss" != "0" ]; then
            local p
            p=$(awk "BEGIN{printf \"%.4f\", $loss/100}")
            ip netns exec r2 iptables -A IMPAIR -o $R2IF -m statistic --mode random --probability "$p" -j DROP
            ip netns exec r2 iptables -A IMPAIR -i $R2IF -m statistic --mode random --probability "$p" -j DROP
        fi
        if [ "$rtt" != "0" ]; then
            ip netns exec r2 iptables -A IMPAIR -o $R2IF -j NFQUEUE --queue-num 1 --queue-bypass
            ip netns exec r2 iptables -A IMPAIR -i $R2IF -j NFQUEUE --queue-num 1 --queue-bypass
            ip netns exec r2 taskset -c 1 "$HERE/nfdelay" -q 1 -d "$half" >"$RUN/nfdelay.log" 2>&1 &
            echo $! >$RUN/nfdelay.pid
            sleep 0.3
        fi
    fi
    echo "impairment set (mechanism: $m): added RTT ${rtt} ms, loss ${loss}% per direction, rate limit ${rate} Mbit (0 = none)"
}

show() {
    echo "mechanism: $(mode)"
    echo "-- r2:$R2IF"; ip netns exec r2 tc qdisc show dev $R2IF
    echo "-- $ROOTIF";  tc qdisc show dev $ROOTIF
    echo "-- r2 IMPAIR chain"; ip netns exec r2 iptables -S IMPAIR 2>/dev/null
    [ -f $RUN/nfdelay.pid ] && echo "-- nfdelay pid $(cat $RUN/nfdelay.pid)"
    return 0
}

case "${1:-}" in
    set) shift; set_all "$@" ;;
    clear) clear_all ;;
    show) show ;;
    mode) mode ;;
    *) sed -n '2,24p' "$0"; exit 1 ;;
esac
