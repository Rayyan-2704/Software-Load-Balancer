#define _GNU_SOURCE
/* nfdelay - fixed-delay packet emulator using NFQUEUE.
 *
 * Fallback for machines whose kernel has no tc netem (for example this
 * project's cloud sandbox). Packets matched by an iptables NFQUEUE rule are
 * held for a fixed delay (plus optional jitter that never reorders packets)
 * and then released with an ACCEPT verdict.
 *
 *   gcc -O2 -o nfdelay nfdelay.c -lnetfilter_queue -lnfnetlink
 *   nfdelay -q 1 -d 10 [-j 2]       # queue 1, 10 ms delay, +-2 ms jitter
 */
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include <errno.h>
#include <poll.h>
#include <signal.h>
#include <time.h>
#include <unistd.h>
#include <sys/socket.h>
#include <arpa/inet.h>
#include <linux/netfilter.h>
#include <libnetfilter_queue/libnetfilter_queue.h>

#ifndef SOL_NETLINK
#define SOL_NETLINK 270
#endif
#ifndef NETLINK_NO_ENOBUFS
#define NETLINK_NO_ENOBUFS 5
#endif

typedef struct { uint32_t id; int64_t release; } item_t;

#define CAP (1 << 20)
static item_t *ring;
static size_t head, count;
static int64_t delay_ns, jitter_ns, last_release;
static volatile sig_atomic_t running = 1;
static unsigned long long n_pkts, n_overflow;

static int64_t now_ns(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (int64_t)ts.tv_sec * 1000000000LL + ts.tv_nsec;
}

static void on_signal(int s) { (void)s; running = 0; }

static int cb(struct nfq_q_handle *qh, struct nfgenmsg *m, struct nfq_data *nfa, void *d) {
    (void)m; (void)d;
    struct nfqnl_msg_packet_hdr *ph = nfq_get_msg_packet_hdr(nfa);
    if (!ph) return 0;
    uint32_t id = ntohl(ph->packet_id);
    n_pkts++;
    if (delay_ns <= 0 || count >= CAP) {
        if (count >= CAP) n_overflow++;
        return nfq_set_verdict(qh, id, NF_ACCEPT, 0, NULL);
    }
    int64_t rel = now_ns() + delay_ns;
    if (jitter_ns > 0) rel += (int64_t)((double)rand() / RAND_MAX * 2.0 * jitter_ns) - jitter_ns;
    if (rel < last_release) rel = last_release;      /* keep FIFO order */
    last_release = rel;
    ring[(head + count) % CAP] = (item_t){ id, rel };
    count++;
    return 0;
}

int main(int argc, char **argv) {
    int qnum = 0, opt;
    double d_ms = 0, j_ms = 0;
    while ((opt = getopt(argc, argv, "q:d:j:")) != -1) {
        if (opt == 'q') qnum = atoi(optarg);
        else if (opt == 'd') d_ms = atof(optarg);
        else if (opt == 'j') j_ms = atof(optarg);
        else { fprintf(stderr, "usage: %s -q N -d delay_ms [-j jitter_ms]\n", argv[0]); return 1; }
    }
    delay_ns = (int64_t)(d_ms * 1e6);
    jitter_ns = (int64_t)(j_ms * 1e6);
    ring = malloc(sizeof(item_t) * CAP);
    if (!ring) return 1;
    signal(SIGINT, on_signal);
    signal(SIGTERM, on_signal);

    struct nfq_handle *h = nfq_open();
    if (!h) { perror("nfq_open"); return 1; }
    struct nfq_q_handle *qh = nfq_create_queue(h, qnum, &cb, NULL);
    if (!qh) { fprintf(stderr, "cannot create queue %d\n", qnum); return 1; }
    nfq_set_mode(qh, NFQNL_COPY_META, 0);
    nfq_set_queue_maxlen(qh, 65535);
    nfnl_rcvbufsiz(nfq_nfnlh(h), 1 << 24);
    int fd = nfq_fd(h);
    int one = 1;
    setsockopt(fd, SOL_NETLINK, NETLINK_NO_ENOBUFS, &one, sizeof one);

    fprintf(stderr, "nfdelay: queue %d delay %.3f ms jitter %.3f ms\n", qnum, d_ms, j_ms);
    char buf[65536];
    struct pollfd pfd = { fd, POLLIN, 0 };
    while (running) {
        struct timespec to, *top = NULL;
        if (count) {
            int64_t dt = ring[head].release - now_ns();
            if (dt < 0) dt = 0;
            to.tv_sec = dt / 1000000000LL;
            to.tv_nsec = dt % 1000000000LL;
            top = &to;
        }
        int r = ppoll(&pfd, 1, top, NULL);
        if (r > 0) {
            for (;;) {
                ssize_t n = recv(fd, buf, sizeof buf, MSG_DONTWAIT);
                if (n < 0) break;
                nfq_handle_packet(h, buf, (int)n);
            }
        }
        int64_t t = now_ns();
        while (count && ring[head].release <= t) {
            nfq_set_verdict(qh, ring[head].id, NF_ACCEPT, 0, NULL);
            head = (head + 1) % CAP;
            count--;
        }
    }
    while (count) {                                   /* flush on exit */
        nfq_set_verdict(qh, ring[head].id, NF_ACCEPT, 0, NULL);
        head = (head + 1) % CAP;
        count--;
    }
    fprintf(stderr, "nfdelay: %llu packets handled\n", n_pkts);
    nfq_destroy_queue(qh);
    nfq_close(h);
    return 0;
}
