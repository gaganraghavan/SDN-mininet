# SDN Mininet Network Utilization Monitor
### Task 19 — SDN Mininet based Simulation Project (Orange Problem)

---

## Problem Statement

Implement an SDN-based Network Utilization Monitor using **Mininet** and **Ryu OpenFlow controller** that:
- Measures and displays bandwidth utilization across the network
- Implements a firewall to block specific host pairs
- Demonstrates allowed vs blocked traffic scenarios
- Updates utilization metrics periodically

---

## Topology

```
h1 (10.0.0.1) ──┐
                s1 ── s2 ── s3 ──┐── h3 (10.0.0.3)
h2 (10.0.0.2) ──┘                └── h4 (10.0.0.4)
```

- 3 OpenFlow switches (s1, s2, s3)
- 4 hosts (h1, h2, h3, h4)
- All links: 100 Mbps, 1ms delay
- Remote Ryu controller at 127.0.0.1:6633

---

## Features

| Feature | Description |
|---|---|
| L2 Learning Switch | MAC learning + match-action flow rule installation |
| Firewall | High-priority DROP rules for blocked IP pairs |
| Utilization Monitor | Byte counters → Mbps calculation → ASCII bar display |
| Periodic Updates | Stats polled every 5 seconds from all switches |

---

## Test Scenarios

### Scenario 1 — Normal Forwarding (ALLOWED)
All host pairs except h1↔h3 can communicate freely.
```
h1 <-> h2  ✅ ALLOWED
h2 <-> h3  ✅ ALLOWED
h3 <-> h4  ✅ ALLOWED
h1 <-> h4  ✅ ALLOWED
```

### Scenario 2 — Firewall Blocking (BLOCKED)
The controller installs high-priority DROP rules on all switches to block h1↔h3.
```
h1 <-> h3  ❌ BLOCKED (firewall rule)
```

---

## Setup & Execution

### Prerequisites
```bash
sudo apt-get install mininet -y
sudo apt-get install openvswitch-switch -y
sudo apt-get install iperf3 -y
sudo service openvswitch-switch start
```

### Install Ryu (in virtual environment)
```bash
python3 -m venv sdn-env311
source sdn-env311/bin/activate
pip install dnspython==2.3.0
pip install eventlet==0.35.2
pip install ryu --ignore-requires-python
```

### Run the Project

**Terminal 1 — Start Ryu Controller:**
```bash
source sdn-env311/bin/activate
ryu-manager monitor.py
```

**Terminal 2 — Start Mininet Topology:**
```bash
sudo mn -c          # clean up first
sudo python3 run_topology.py
```

---

## Expected Output

### Ryu Terminal (Terminal 1)
```
[FIREWALL] DROP rule installed: 10.0.0.1 <-> 10.0.0.3
[+] Switch connected  dpid=0000000000000001
[ALLOWED]  10.0.0.1 -> 10.0.0.2
[FIREWALL] BLOCKED  10.0.0.1 -> 10.0.0.3

======================================================================
  Network Utilization Report  |  2026-04-14 04:08:10
  Switch DPID : 0000000000000001
======================================================================
  Port       TX Bytes       RX Bytes    TX Mbps    RX Mbps
----------------------------------------------------------------------
  1        10,048,224          1,964    16.073M     0.002M
  2             9,623     10,043,326     0.013M    16.066M
======================================================================
  Utilization  (link capacity = 100 Mbps)
  Port    Bar                                        Total
  ------------------------------------------------------------
  1       |████████░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░|  16.1%
  2       |████████░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░|  16.1%
```

### Mininet Terminal (Terminal 2)
```
*** SCENARIO 1: Normal Forwarding — pingAll
h1 -> h2 X h4        (h3 blocked)
h2 -> h1 h3 h4
*** Results: 25% dropped

*** SCENARIO 2: Firewall Test — h1 ping h3 (should FAIL)
*** [PASS] h1 -> h3 is correctly BLOCKED by firewall

*** Firewall Test — h1 ping h2 (should PASS)
*** [PASS] h1 -> h2 is correctly ALLOWED
```

---

## Useful CLI Commands (inside Mininet)

```bash
# Test all connectivity
mininet> pingall

# Verify firewall blocking
mininet> h1 ping h3 -c 3        # should FAIL (100% loss)
mininet> h1 ping h2 -c 3        # should PASS (0% loss)

# Check flow rules installed by controller
mininet> sh ovs-ofctl -O OpenFlow13 dump-flows s1

# Check port statistics
mininet> sh ovs-ofctl -O OpenFlow13 dump-ports s1

# Generate extra traffic manually
mininet> h1 iperf3 -s -p 5210 -D
mininet> h2 iperf3 -c h1 -b 50M -t 30 -p 5210 &
```

---

## Files

| File | Description |
|---|---|
| `monitor.py` | Ryu SDN controller — firewall + L2 switch + utilization monitor |
| `run_topology.py` | Mininet topology + automated test scenarios |
| `README.md` | This file |

---

## References

- [Mininet Documentation](http://mininet.org/walkthrough/)
- [Ryu SDN Framework](https://ryu.readthedocs.io/en/latest/)
- [OpenFlow 1.3 Specification](https://opennetworking.org/wp-content/uploads/2014/10/openflow-spec-v1.3.0.pdf)
- [Open vSwitch Documentation](https://docs.openvswitch.org/)
