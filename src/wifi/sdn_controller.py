"""Minimal Ryu OpenFlow 1.3 learning switch for initial Mininet-WiFi tests.

Run: ryu-manager src/wifi/sdn_controller.py
This is NOT congestion-aware routing and should not be used on a topology
with uncontrolled Layer-2 loops (e.g. a fully active switch triangle).

Roaming: Wi-Fi stations change ports when they move to another AP. Learned
flows therefore expire after IDLE_TIMEOUT seconds without traffic, and when a
known MAC address shows up on a different port, the flows that still send
traffic to its old port are deleted at once.
"""
from ryu.base import app_manager
from ryu.controller import ofp_event
from ryu.controller.handler import CONFIG_DISPATCHER, MAIN_DISPATCHER, set_ev_cls
from ryu.ofproto import ofproto_v1_3
from ryu.lib.packet import packet, ethernet, ether_types


IDLE_TIMEOUT = 30      # seconds; stale paths of a station that left disappear
HARD_TIMEOUT = 300     # seconds; re-learn every path at least this often


class LearningSwitch13(app_manager.RyuApp):
    OFP_VERSIONS = [ofproto_v1_3.OFP_VERSION]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.mac_to_port = {}

    @set_ev_cls(ofp_event.EventOFPSwitchFeatures, CONFIG_DISPATCHER)
    def switch_features_handler(self, ev):
        datapath = ev.msg.datapath
        ofproto = datapath.ofproto
        parser = datapath.ofproto_parser
        match = parser.OFPMatch()
        actions = [parser.OFPActionOutput(ofproto.OFPP_CONTROLLER,
                                          ofproto.OFPCML_NO_BUFFER)]
        self.add_flow(datapath, 0, match, actions)   # table-miss: permanent
        self.logger.info('Connected switch dpid=%s', datapath.id)

    def add_flow(self, datapath, priority, match, actions,
                 idle_timeout=0, hard_timeout=0):
        parser = datapath.ofproto_parser
        inst = [parser.OFPInstructionActions(datapath.ofproto.OFPIT_APPLY_ACTIONS,
                                             actions)]
        mod = parser.OFPFlowMod(datapath=datapath, priority=priority,
                                match=match, instructions=inst,
                                idle_timeout=idle_timeout,
                                hard_timeout=hard_timeout)
        datapath.send_msg(mod)

    def forget_destination(self, datapath, mac):
        """Delete every learned flow that forwards to ``mac`` (its port is
        out of date because the station moved)."""
        ofproto = datapath.ofproto
        parser = datapath.ofproto_parser
        mod = parser.OFPFlowMod(datapath=datapath, command=ofproto.OFPFC_DELETE,
                                table_id=ofproto.OFPTT_ALL,
                                out_port=ofproto.OFPP_ANY,
                                out_group=ofproto.OFPG_ANY,
                                priority=1, match=parser.OFPMatch(eth_dst=mac))
        datapath.send_msg(mod)

    @set_ev_cls(ofp_event.EventOFPPacketIn, MAIN_DISPATCHER)
    def packet_in_handler(self, ev):
        msg = ev.msg
        dp = msg.datapath
        ofproto = dp.ofproto
        parser = dp.ofproto_parser
        in_port = msg.match['in_port']
        pkt = packet.Packet(msg.data)
        eth = pkt.get_protocol(ethernet.ethernet)
        if eth is None or eth.ethertype == ether_types.ETH_TYPE_LLDP:
            return
        dpid = dp.id
        table = self.mac_to_port.setdefault(dpid, {})
        old_port = table.get(eth.src)
        if old_port is not None and old_port != in_port:
            self.logger.info('dpid=%s: %s moved from port %s to %s',
                             dpid, eth.src, old_port, in_port)
            self.forget_destination(dp, eth.src)
        table[eth.src] = in_port
        out_port = table.get(eth.dst, ofproto.OFPP_FLOOD)
        actions = [parser.OFPActionOutput(out_port)]
        if out_port != ofproto.OFPP_FLOOD:
            match = parser.OFPMatch(in_port=in_port, eth_dst=eth.dst)
            self.add_flow(dp, 1, match, actions,
                          idle_timeout=IDLE_TIMEOUT, hard_timeout=HARD_TIMEOUT)
        data = msg.data if msg.buffer_id == ofproto.OFP_NO_BUFFER else None
        out = parser.OFPPacketOut(datapath=dp, buffer_id=msg.buffer_id,
                                  in_port=in_port, actions=actions, data=data)
        dp.send_msg(out)
