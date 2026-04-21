#!/usr/bin/env python3
"""
run_topology.py — SDN Mininet Topology + Test Scenarios
=========================================================
Task 19: Network Utilization Monitor

Topology:
    h1 (10.0.0.1) ──┐
                    s1 ── s2 ── s3 ──┐── h3 (10.0.0.3)
    h2 (10.0.0.2) ──┘                └── h4 (10.0.0.4)

Test Scenarios:
    Scenario 1 — ALLOWED  : h1 <-> h2, h2 <-> h3, h3 <-> h4 (normal forwarding)
    Scenario 2 — BLOCKED  : h1 <-> h3 (firewall DROP rule installed by controller)

Run AFTER starting the Ryu controller:
    source sdn-env311/bin/activate
    ryu-manager monitor.py

Then in a second terminal:
    sudo python3 run_topology.py
"""

from mininet.net import Mininet
from mininet.node import RemoteController, OVSKernelSwitch
from mininet.link import TCLink
from mininet.cli import CLI
from mininet.log import setLogLevel, info
import time


def run():
    setLogLevel('info')

    net = Mininet(
        controller=RemoteController,
        switch=OVSKernelSwitch,
        link=TCLink,
        autoSetMacs=True
    )

    # ── Controller ────────────────────────────────────────────────────────────
    info("*** Adding Ryu controller (127.0.0.1:6633)\n")
    net.addController(
        'c0',
        controller=RemoteController,
        ip='127.0.0.1',
        port=6633
    )

    # ── Switches ──────────────────────────────────────────────────────────────
    info("*** Adding switches\n")
    s1 = net.addSwitch('s1', protocols='OpenFlow13')
    s2 = net.addSwitch('s2', protocols='OpenFlow13')
    s3 = net.addSwitch('s3', protocols='OpenFlow13')

    # ── Hosts ─────────────────────────────────────────────────────────────────
    info("*** Adding hosts\n")
    h1 = net.addHost('h1', ip='10.0.0.1/24')
    h2 = net.addHost('h2', ip='10.0.0.2/24')
    h3 = net.addHost('h3', ip='10.0.0.3/24')
    h4 = net.addHost('h4', ip='10.0.0.4/24')

    # ── Links (100 Mbps, 1 ms delay) ─────────────────────────────────────────
    info("*** Adding links\n")
    lo = dict(bw=100, delay='1ms', use_htb=True)
    net.addLink(h1, s1, **lo)
    net.addLink(h2, s1, **lo)
    net.addLink(s1, s2, **lo)
    net.addLink(s2, s3, **lo)
    net.addLink(h3, s3, **lo)
    net.addLink(h4, s3, **lo)

    # ── Start network ─────────────────────────────────────────────────────────
    info("*** Starting network\n")
    net.start()
    time.sleep(2)   # let controller install flow rules

    # ══════════════════════════════════════════════════════════════════════════
    # SCENARIO 1: Normal Forwarding (ALLOWED pairs)
    # ══════════════════════════════════════════════════════════════════════════
    info("\n" + "=" * 60 + "\n")
    info("*** SCENARIO 1: Normal Forwarding — pingAll\n")
    info("    Expected: h1<->h2, h2<->h4, h3<->h4 PASS\n")
    info("              h1<->h3 FAIL (firewall blocks it)\n")
    info("=" * 60 + "\n")
    net.pingAll()

    # ══════════════════════════════════════════════════════════════════════════
    # SCENARIO 2: Firewall Validation (BLOCKED pair)
    # ══════════════════════════════════════════════════════════════════════════
    info("\n" + "=" * 60 + "\n")
    info("*** SCENARIO 2: Firewall Test — h1 ping h3 (should FAIL)\n")
    info("=" * 60 + "\n")
    result = net.ping([h1, h3], timeout=2)
    if result == 100.0:
        info("*** [PASS] h1 -> h3 is correctly BLOCKED by firewall\n")
    else:
        info("*** [FAIL] h1 -> h3 should be blocked but got through\n")

    info("\n*** Firewall Test — h1 ping h2 (should PASS)\n")
    result2 = net.ping([h1, h2], timeout=2)
    if result2 == 0.0:
        info("*** [PASS] h1 -> h2 is correctly ALLOWED\n")
    else:
        info("*** [FAIL] h1 -> h2 should be allowed\n")

    # ── iperf3 Traffic Generation ─────────────────────────────────────────────
    info("\n*** Starting iperf3 traffic for utilization monitoring\n")
    h1.cmd('iperf3 -s -D -p 5201')
    h3.cmd('iperf3 -s -D -p 5202')
    time.sleep(1)

    # h2 -> h1 : 20 Mbps (ALLOWED)
    h2.cmd('iperf3 -c 10.0.0.1 -u -b 20M -t 60 -p 5201 &')
    # h4 -> h3 : 30 Mbps (ALLOWED)
    h4.cmd('iperf3 -c 10.0.0.3 -u -b 30M -t 60 -p 5202 &')

    info("*** Traffic started. Watch Terminal 1 (Ryu) for utilization output.\n")
    info("\n*** Useful CLI commands:\n")
    info("    pingall                          — test all host connectivity\n")
    info("    h1 ping h3 -c 3                 — verify firewall blocks h1->h3\n")
    info("    h1 ping h2 -c 3                 — verify h1->h2 is allowed\n")
    info("    sh ovs-ofctl -O OpenFlow13 dump-flows s1  — show flow table\n")
    info("    sh ovs-ofctl -O OpenFlow13 dump-ports s1  — show port stats\n")
    info("\n*** Type 'exit' to quit.\n")

    CLI(net)

    info("*** Stopping network\n")
    net.stop()


if __name__ == '__main__':
    run()