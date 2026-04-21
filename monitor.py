"""
Network Utilization Monitor + Firewall - Ryu SDN Controller
============================================================
Task 19: SDN Mininet based Simulation Project

Features:
  - L2 Learning Switch (packet_in + match-action flow rules)
  - Firewall: blocks traffic between specific host pairs
  - Network Utilization Monitoring (byte counters, bandwidth, ASCII bars)
  - Periodic stats polling every 5 seconds

Topology:
    h1 (10.0.0.1) ──┐
                    s1 ── s2 ── s3 ──┐── h3 (10.0.0.3)
    h2 (10.0.0.2) ──┘                └── h4 (10.0.0.4)

Firewall Rule (Scenario 2 - Blocked):
    h1 <──BLOCKED──> h3   (10.0.0.1 <-> 10.0.0.3)
    All other pairs: ALLOWED (Scenario 1)

Compatible with: Ryu 4.34, Python 3.11, OpenFlow 1.3
"""

from ryu.base import app_manager
from ryu.controller import ofp_event
from ryu.controller.handler import (CONFIG_DISPATCHER, MAIN_DISPATCHER,
                                    DEAD_DISPATCHER, set_ev_cls)
from ryu.ofproto import ofproto_v1_3
from ryu.lib.packet import packet, ethernet, ipv4
from ryu.lib import hub
import time
import datetime

# ── Configuration ─────────────────────────────────────────────────────────────
MONITOR_INTERVAL   = 5    # seconds between stats polls
LINK_CAPACITY_MBPS = 100  # assumed link speed for utilisation %

# Firewall: list of (src_ip, dst_ip) pairs to BLOCK (bidirectional)
BLOCKED_PAIRS = [
    ('10.0.0.1', '10.0.0.3'),   # h1 <-> h3 BLOCKED
]
# ─────────────────────────────────────────────────────────────────────────────


class NetworkUtilizationMonitor(app_manager.RyuApp):
    """
    Ryu SDN Controller implementing:
    1. L2 Learning Switch  — packet_in events + match+action flow rules
    2. Firewall            — DROP rules for blocked IP pairs (high priority)
    3. Utilisation Monitor — periodic port stats + ASCII bar display
    """
    OFP_VERSIONS = [ofproto_v1_3.OFP_VERSION]

    def __init__(self, *args, **kwargs):
        super(NetworkUtilizationMonitor, self).__init__(*args, **kwargs)
        self.datapaths  = {}   # dpid -> datapath
        self.port_stats = {}   # (dpid, port_no) -> (tx_bytes, rx_bytes, ts)
        self.bandwidth  = {}   # (dpid, port_no) -> (tx_mbps, rx_mbps)
        self.mac_table  = {}   # dpid -> {mac -> port_no}

        # Background thread: polls port stats every MONITOR_INTERVAL seconds
        self.monitor_thread = hub.spawn(self._monitor_loop)
        self.logger.info("=" * 60)
        self.logger.info("  SDN Network Monitor + Firewall started")
        self.logger.info("  Blocked pairs: %s", BLOCKED_PAIRS)
        self.logger.info("=" * 60)

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _is_blocked(self, src_ip, dst_ip):
        """Return True if this src->dst flow is in the firewall blocklist."""
        for (a, b) in BLOCKED_PAIRS:
            if (src_ip == a and dst_ip == b) or (src_ip == b and dst_ip == a):
                return True
        return False

    def _add_flow(self, datapath, priority, match, actions,
                  idle_timeout=0, hard_timeout=0):
        """Install a forwarding flow rule on a switch."""
        ofproto = datapath.ofproto
        parser  = datapath.ofproto_parser
        inst = [parser.OFPInstructionActions(
            ofproto.OFPIT_APPLY_ACTIONS, actions)]
        mod = parser.OFPFlowMod(
            datapath=datapath,
            priority=priority,
            match=match,
            instructions=inst,
            idle_timeout=idle_timeout,
            hard_timeout=hard_timeout
        )
        datapath.send_msg(mod)

    def _drop_flow(self, datapath, priority, match,
                   idle_timeout=0, hard_timeout=0):
        """Install a DROP rule (empty action list = drop all matched packets)."""
        parser = datapath.ofproto_parser
        inst   = [parser.OFPInstructionActions(
            datapath.ofproto.OFPIT_APPLY_ACTIONS, [])]
        mod = parser.OFPFlowMod(
            datapath=datapath,
            priority=priority,
            match=match,
            instructions=inst,
            idle_timeout=idle_timeout,
            hard_timeout=hard_timeout
        )
        datapath.send_msg(mod)

    # ── Switch lifecycle ──────────────────────────────────────────────────────

    @set_ev_cls(ofp_event.EventOFPSwitchFeatures, CONFIG_DISPATCHER)
    def switch_features_handler(self, ev):
        """
        Called when a switch first connects to the controller.
        - Installs table-miss flow (sends unmatched packets to controller)
        - Pre-installs high-priority DROP rules for blocked IP pairs
        """
        datapath = ev.msg.datapath
        ofproto  = datapath.ofproto
        parser   = datapath.ofproto_parser

        # Table-miss: priority 0 → send all unmatched packets to controller
        match   = parser.OFPMatch()
        actions = [parser.OFPActionOutput(ofproto.OFPP_CONTROLLER,
                                          ofproto.OFPCML_NO_BUFFER)]
        self._add_flow(datapath, priority=0, match=match, actions=actions)

        # Firewall DROP rules at priority 100 (higher than forwarding rules)
        for (src_ip, dst_ip) in BLOCKED_PAIRS:
            # Block src -> dst direction
            m1 = parser.OFPMatch(eth_type=0x0800,
                                 ipv4_src=src_ip, ipv4_dst=dst_ip)
            self._drop_flow(datapath, priority=100, match=m1)

            # Block dst -> src direction (bidirectional)
            m2 = parser.OFPMatch(eth_type=0x0800,
                                 ipv4_src=dst_ip, ipv4_dst=src_ip)
            self._drop_flow(datapath, priority=100, match=m2)

            self.logger.info(
                "[FIREWALL] DROP rule installed: %s <-> %s  dpid=%016x",
                src_ip, dst_ip, datapath.id)

        self.logger.info("[+] Switch connected  dpid=%016x", datapath.id)

    @set_ev_cls(ofp_event.EventOFPStateChange,
                [MAIN_DISPATCHER, DEAD_DISPATCHER])
    def state_change_handler(self, ev):
        """Track switches connecting and disconnecting."""
        datapath = ev.datapath
        if ev.state == MAIN_DISPATCHER:
            self.datapaths[datapath.id] = datapath
            self.logger.info("[+] Registered   dpid=%016x", datapath.id)
        elif ev.state == DEAD_DISPATCHER:
            self.datapaths.pop(datapath.id, None)
            if datapath.id is not None:
                self.logger.info("[-] Unregistered dpid=%016x", datapath.id)

    # ── Packet-In handler ─────────────────────────────────────────────────────

    @set_ev_cls(ofp_event.EventOFPPacketIn, MAIN_DISPATCHER)
    def packet_in_handler(self, ev):
        """
        Handles packets that hit the table-miss rule.
        1. Checks IP-level firewall rules → drops blocked pairs
        2. Performs L2 MAC learning
        3. Installs match+action forwarding flow rules
        4. Forwards the current packet
        """
        msg      = ev.msg
        datapath = msg.datapath
        ofproto  = datapath.ofproto
        parser   = datapath.ofproto_parser
        in_port  = msg.match['in_port']
        dpid     = datapath.id

        pkt     = packet.Packet(msg.data)
        eth_pkt = pkt.get_protocol(ethernet.ethernet)
        if eth_pkt is None:
            return   # ignore non-ethernet frames

        dst = eth_pkt.dst
        src = eth_pkt.src

        # ── Firewall check (IP packets only) ──────────────────────────────
        ip_pkt = pkt.get_protocol(ipv4.ipv4)
        if ip_pkt:
            if self._is_blocked(ip_pkt.src, ip_pkt.dst):
                self.logger.warning(
                    "[FIREWALL] BLOCKED  %s -> %s  dpid=%016x port=%s",
                    ip_pkt.src, ip_pkt.dst, dpid, in_port)
                return   # drop packet; flow rule handles future packets
            else:
                self.logger.info(
                    "[ALLOWED]  %s -> %s  dpid=%016x port=%s",
                    ip_pkt.src, ip_pkt.dst, dpid, in_port)

        # ── L2 MAC learning ───────────────────────────────────────────────
        self.mac_table.setdefault(dpid, {})
        self.mac_table[dpid][src] = in_port

        out_port = self.mac_table[dpid].get(dst, ofproto.OFPP_FLOOD)
        actions  = [parser.OFPActionOutput(out_port)]

        # Install a forwarding flow rule when destination is known
        if out_port != ofproto.OFPP_FLOOD:
            match = parser.OFPMatch(in_port=in_port, eth_dst=dst, eth_src=src)
            self._add_flow(datapath, priority=1, match=match,
                           actions=actions, idle_timeout=30, hard_timeout=120)
            self.logger.info(
                "[FLOW] Installed forwarding rule: dpid=%016x %s -> %s port=%s",
                dpid, src, dst, out_port)

        # Forward the current packet out
        data = msg.data if msg.buffer_id == ofproto.OFP_NO_BUFFER else None
        out  = parser.OFPPacketOut(
            datapath=datapath,
            buffer_id=msg.buffer_id,
            in_port=in_port,
            actions=actions,
            data=data
        )
        datapath.send_msg(out)

    # ── Monitoring loop ───────────────────────────────────────────────────────

    def _monitor_loop(self):
        """Background thread: polls port statistics from every switch."""
        while True:
            for dp in list(self.datapaths.values()):
                self._request_port_stats(dp)
            hub.sleep(MONITOR_INTERVAL)

    def _request_port_stats(self, datapath):
        """Send OFPPortStatsRequest to collect byte/packet counters."""
        parser  = datapath.ofproto_parser
        ofproto = datapath.ofproto
        req = parser.OFPPortStatsRequest(datapath, 0, ofproto.OFPP_ANY)
        datapath.send_msg(req)

    # ── Port stats reply ──────────────────────────────────────────────────────

    @set_ev_cls(ofp_event.EventOFPPortStatsReply, MAIN_DISPATCHER)
    def port_stats_reply_handler(self, ev):
        """
        Receives port statistics reply from a switch.
        Calculates TX/RX bandwidth (Mbps) between polls and displays results.
        """
        now       = time.time()
        dpid      = ev.msg.datapath.id
        body      = ev.msg.body
        timestamp = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')

        print("\n" + "=" * 70)
        print(f"  Network Utilization Report  |  {timestamp}")
        print(f"  Switch DPID : {dpid:016x}")
        print("=" * 70)
        print(f"  {'Port':<6} {'TX Bytes':>14} {'RX Bytes':>14} "
              f"{'TX Mbps':>10} {'RX Mbps':>10}")
        print("-" * 70)

        for stat in sorted(body, key=lambda s: s.port_no):
            port_no = stat.port_no
            if port_no == ev.msg.datapath.ofproto.OFPP_LOCAL:
                continue   # skip reserved local port

            tx_bytes = stat.tx_bytes
            rx_bytes = stat.rx_bytes
            key      = (dpid, port_no)

            tx_mbps = rx_mbps = 0.0
            if key in self.port_stats:
                prev_tx, prev_rx, prev_time = self.port_stats[key]
                elapsed = now - prev_time
                if elapsed > 0:
                    tx_mbps = (tx_bytes - prev_tx) * 8 / elapsed / 1_000_000
                    rx_mbps = (rx_bytes - prev_rx) * 8 / elapsed / 1_000_000

            self.port_stats[key] = (tx_bytes, rx_bytes, now)
            self.bandwidth[key]  = (tx_mbps, rx_mbps)

            print(f"  {port_no:<6} {tx_bytes:>14,} {rx_bytes:>14,} "
                  f"{tx_mbps:>9.3f}M {rx_mbps:>9.3f}M")

        print("=" * 70)
        self._display_bars(dpid)

    def _display_bars(self, dpid):
        """Print ASCII utilisation bars for each port of the given switch."""
        print(f"\n  Utilization  (link capacity = {LINK_CAPACITY_MBPS} Mbps)")
        print(f"  {'Port':<6}  {'Bar':^42}  Total")
        print(f"  {'-' * 60}")

        for (d, port_no), (tx, rx) in sorted(self.bandwidth.items()):
            if d != dpid:
                continue
            total_mbps = tx + rx
            pct        = min(total_mbps / LINK_CAPACITY_MBPS * 100, 100)
            filled     = int(pct * 40 / 100)
            bar        = "█" * filled + "░" * (40 - filled)
            print(f"  {port_no:<6}  |{bar}|  {pct:5.1f}%  "
                  f"({tx:.2f}Up {rx:.2f}Down Mbps)")
        print()