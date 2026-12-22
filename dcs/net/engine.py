"""NetSim Studio simulation engine: PCs, switches (VLAN/802.1Q), routers
(static routes, router-on-a-stick), ARP, ICMP ping/traceroute, packet capture
and misconfiguration diagnostics. No GUI code here."""
import copy
import ipaddress

BCAST = "ff:ff:ff:ff:ff:ff"
MAX_TX_PER_RUN = 400          # guards against switching loops (no STP in this sim)

SWITCH_PORTS = 12
ROUTER_PORTS = 4


class Interface:
    def __init__(self, dev, name, mac):
        self.dev = dev
        self.name = name
        self.mac = mac
        self.link = None
        # layer-3 (PC / router)
        self.ip = None
        self.mask = None
        # layer-2 (switch)
        self.mode = "access"
        self.vlan = 1
        self.trunk_vlans = None        # None = all VLANs allowed
        # router sub-interfaces: vlan -> [ip, mask]
        self.subifs = {}

    @property
    def fullname(self):
        return f"{self.dev.name}:{self.name}"

    @property
    def peer(self):
        if self.link is None:
            return None
        return self.link.other(self)

    def network(self):
        if self.ip and self.mask:
            return ipaddress.ip_interface(f"{self.ip}/{self.mask}").network
        return None


class Link:
    def __init__(self, a, b, cable):
        self.a, self.b, self.cable = a, b, cable

    def other(self, iface):
        return self.b if iface is self.a else self.a

    @property
    def needs_cross(self):
        return (self.a.dev.kind == "switch") == (self.b.dev.kind == "switch")

    @property
    def ok(self):
        return (self.cable == "cross") == self.needs_cross


# ----------------------------------------------------------------- helpers
def _icmp_summary(pkt):
    ic = pkt["icmp"]
    t = ic["type"]
    if t == "echo-request":
        return f"Echo request  id={ic['id']} seq={ic['seq']} ttl={pkt['ttl']}"
    if t == "echo-reply":
        return f"Echo reply  id={ic['id']} seq={ic['seq']} ttl={pkt['ttl']}"
    if t == "time-exceeded":
        return "ICMP Time exceeded (TTL expired in transit)"
    return "ICMP Destination unreachable"


def frame_summary(f):
    if f["type"] == "ARP":
        a = f["payload"]
        if a["op"] == "request":
            return f"ARP: Who has {a['target_ip']}? Tell {a['sender_ip']}"
        return f"ARP: {a['sender_ip']} is at {a['sender_mac']}"
    p = f["payload"]
    return f"ICMP {p['src']} -> {p['dst']}: {_icmp_summary(p)}"


def _mk_icmp(typ, src, dst, ttl=64, ident=0, seq=0, orig=None):
    return {"src": src, "dst": dst, "ttl": ttl, "proto": "ICMP",
            "icmp": {"type": typ, "id": ident, "seq": seq, "orig_dst": orig}}


class Device:
    kind = "device"

    def __init__(self, net, name, x=0, y=0):
        self.net = net
        self.name = name
        self.x, self.y = x, y
        self.ifaces = {}
        self.arp = {}

    def add_iface(self, name):
        i = Interface(self, name, self.net.new_mac())
        self.ifaces[name] = i
        return i

    def free_ifaces(self):
        return [i for i in self.ifaces.values() if i.link is None]

    def receive(self, iface, frame):
        raise NotImplementedError

    def drop(self, why):
        self.net.log_drop(self, why)

    # ARP shared by PC and router -----------------------------------------
    def _arp_reply_if_mine(self, iface, frame, my_ip, my_mac, vlan):
        a = frame["payload"]
        if a["op"] == "request":
            self.arp[a["sender_ip"]] = a["sender_mac"]
            if a["target_ip"] == my_ip:
                rep = {"src": my_mac, "dst": a["sender_mac"], "vlan": vlan,
                       "type": "ARP",
                       "payload": {"op": "reply", "sender_mac": my_mac, "sender_ip": my_ip,
                                   "target_mac": a["sender_mac"], "target_ip": a["sender_ip"]}}
                self.net.transmit(iface, rep)
        else:
            self.arp[a["sender_ip"]] = a["sender_mac"]

    def _arp_request(self, iface, my_ip, my_mac, target_ip, vlan):
        req = {"src": my_mac, "dst": BCAST, "vlan": vlan, "type": "ARP",
               "payload": {"op": "request", "sender_mac": my_mac, "sender_ip": my_ip,
                           "target_mac": "00:00:00:00:00:00", "target_ip": target_ip}}
        self.net.transmit(iface, req)


# --------------------------------------------------------------------- PC
class PC(Device):
    kind = "pc"

    def __init__(self, net, name, x=0, y=0):
        super().__init__(net, name, x, y)
        self.nic = self.add_iface("eth0")
        self.gateway = None
        self.inbox = []

    @property
    def ip(self):
        return self.nic.ip

    def receive(self, iface, frame):
        if frame["vlan"] is not None:
            return self.drop("received a VLAN-tagged frame on a host NIC (discarded)")
        if frame["dst"] not in (iface.mac, BCAST):
            return
        if not self.nic.ip:
            return self.drop("no IP address configured; frame ignored")
        if frame["type"] == "ARP":
            return self._arp_reply_if_mine(iface, frame, self.nic.ip, iface.mac, None)
        pkt = frame["payload"]
        if pkt["dst"] != self.nic.ip:
            return
        ic = pkt["icmp"]
        if ic["type"] == "echo-request":
            self.send_ip(_mk_icmp("echo-reply", self.nic.ip, pkt["src"],
                                  ident=ic["id"], seq=ic["seq"]))
        else:
            self.inbox.append({"type": ic["type"], "from": pkt["src"], "id": ic["id"],
                               "seq": ic["seq"], "ttl": pkt["ttl"]})

    # --- sending ---------------------------------------------------------
    def next_hop(self, dst):
        n = self.nic.network()
        if n is None:
            raise RuntimeError("This PC has no IP address / mask configured")
        if ipaddress.ip_address(dst) in n:
            return dst
        if not self.gateway:
            raise RuntimeError("Destination is on another network and no default gateway is set")
        return self.gateway

    def resolve(self, ip):
        if ip not in self.arp:
            self._arp_request(self.nic, self.nic.ip, self.nic.mac, ip, None)
        return self.arp.get(ip)

    def send_ip(self, pkt):
        try:
            nh = self.next_hop(pkt["dst"])
        except RuntimeError as e:
            self.inbox.append({"type": "local-error", "from": self.name, "msg": str(e),
                               "id": pkt["icmp"]["id"], "seq": pkt["icmp"]["seq"]})
            return
        mac = self.resolve(nh)
        if not mac:
            self.inbox.append({"type": "arp-failed", "from": self.name, "msg": nh,
                               "id": pkt["icmp"]["id"], "seq": pkt["icmp"]["seq"]})
            return
        self.net.transmit(self.nic, {"src": self.nic.mac, "dst": mac, "vlan": None,
                                     "type": "IPv4", "payload": pkt})

    # --- user commands ---------------------------------------------------
    def ping(self, dst, count=4):
        results = []
        ident = self.net.next_id()
        for seq in range(1, count + 1):
            self.net.begin_run()
            self.inbox.clear()
            self.send_ip(_mk_icmp("echo-request", self.nic.ip or "0.0.0.0", dst,
                                  ident=ident, seq=seq))
            results.append(self._interpret(dst, ident, seq))
        return results

    def _interpret(self, dst, ident, seq):
        for m in self.inbox:
            if m.get("seq") != seq or m.get("id") != ident:
                continue
            t = m["type"]
            if t == "echo-reply" and m["from"] == dst:
                return {"seq": seq, "ok": True, "from": m["from"], "ttl": m["ttl"],
                        "text": f"Reply from {m['from']}: seq={seq} ttl={m['ttl']}"}
            if t == "dest-unreachable":
                return {"seq": seq, "ok": False,
                        "text": f"Reply from {m['from']}: Destination host unreachable"}
            if t == "time-exceeded":
                return {"seq": seq, "ok": False,
                        "text": f"Reply from {m['from']}: TTL expired in transit"}
            if t == "local-error":
                return {"seq": seq, "ok": False, "text": f"Error: {m['msg']}"}
            if t == "arp-failed":
                return {"seq": seq, "ok": False,
                        "text": f"Request timed out (no ARP reply for {m['msg']})"}
        return {"seq": seq, "ok": False, "text": "Request timed out."}

    def traceroute(self, dst, max_hops=8):
        lines = []
        ident = self.net.next_id()
        for ttl in range(1, max_hops + 1):
            self.net.begin_run()
            self.inbox.clear()
            self.send_ip(_mk_icmp("echo-request", self.nic.ip or "0.0.0.0", dst,
                                  ttl=ttl, ident=ident, seq=ttl))
            hit = None
            for m in self.inbox:
                if m.get("id") == ident and m["type"] in (
                        "time-exceeded", "echo-reply", "dest-unreachable"):
                    hit = m
                    break
            if hit is None:
                lines.append(f"{ttl:>2}  * * *  Request timed out")
                break
            if hit["type"] == "time-exceeded":
                lines.append(f"{ttl:>2}  {hit['from']}")
            elif hit["type"] == "echo-reply":
                lines.append(f"{ttl:>2}  {hit['from']}  (destination reached)")
                break
            else:
                lines.append(f"{ttl:>2}  {hit['from']}  destination unreachable")
                break
        return lines


# ----------------------------------------------------------------- Switch
class Switch(Device):
    kind = "switch"

    def __init__(self, net, name, x=0, y=0):
        super().__init__(net, name, x, y)
        for i in range(1, SWITCH_PORTS + 1):
            self.add_iface(f"Fa0/{i}")
        self.vlans = {1: "default"}
        self.mac_table = {}

    def set_access(self, port, vlan):
        i = self.ifaces[port]
        i.mode, i.vlan = "access", int(vlan)
        self.vlans.setdefault(int(vlan), f"VLAN{int(vlan):04d}")

    def set_trunk(self, port, allowed=None):
        i = self.ifaces[port]
        i.mode = "trunk"
        i.trunk_vlans = None if not allowed else {int(v) for v in allowed}

    def receive(self, iface, frame):
        if iface.mode == "access":
            if frame["vlan"] is not None:
                return self.drop(f"{iface.name}: tagged frame arrived on access port (discarded)")
            v = iface.vlan
            if v not in self.vlans:
                return self.drop(f"{iface.name}: VLAN {v} does not exist on this switch")
        else:
            v = frame["vlan"] if frame["vlan"] is not None else 1
            if iface.trunk_vlans is not None and v not in iface.trunk_vlans:
                return self.drop(f"{iface.name}: VLAN {v} not allowed on trunk")
        if frame["src"] != BCAST:
            self.mac_table[(v, frame["src"])] = iface.name
        out = self.mac_table.get((v, frame["dst"])) if frame["dst"] != BCAST else None
        if out and out != iface.name:
            self._egress(self.ifaces[out], v, frame)
        elif out == iface.name:
            return
        else:
            for p in self.ifaces.values():
                if p is not iface:
                    self._egress(p, v, frame)

    def _egress(self, port, v, frame):
        if port.link is None:
            return
        if port.mode == "access":
            if port.vlan != v:
                return
            tag = None
        else:
            if port.trunk_vlans is not None and v not in port.trunk_vlans:
                return
            tag = None if v == 1 else v
        f = copy.deepcopy(frame)
        f["vlan"] = tag
        self.net.transmit(port, f)


# ----------------------------------------------------------------- Router
class Router(Device):
    kind = "router"

    def __init__(self, net, name, x=0, y=0):
        super().__init__(net, name, x, y)
        for i in range(ROUTER_PORTS):
            self.add_iface(f"Gi0/{i}")
        self.routes = []        # list of (network_cidr, next_hop_ip)

    # logical interfaces: (iface, vlan_or_None, ip, mask)
    def logical(self):
        out = []
        for i in self.ifaces.values():
            if i.ip:
                out.append((i, None, i.ip, i.mask))
            for v, (ip, mask) in sorted(i.subifs.items()):
                if ip:
                    out.append((i, v, ip, mask))
        return out

    def own_ips(self):
        return {ip for (_, _, ip, _) in self.logical()}

    def _ingress(self, iface, vlan):
        for (i, v, ip, mask) in self.logical():
            if i is iface and v == vlan:
                return (i, v, ip, mask)
        return None

    def receive(self, iface, frame):
        if frame["dst"] not in (iface.mac, BCAST):
            return
        lg = self._ingress(iface, frame["vlan"])
        if lg is None:
            if frame["vlan"] is None:
                return self.drop(f"{iface.name}: no IP configured on this interface")
            return self.drop(f"{iface.name}: no sub-interface for VLAN {frame['vlan']}")
        i, v, ip, mask = lg
        if frame["type"] == "ARP":
            return self._arp_reply_if_mine(i, frame, ip, i.mac, v)
        pkt = frame["payload"]
        if pkt["dst"] in self.own_ips():
            ic = pkt["icmp"]
            if ic["type"] == "echo-request":
                self.forward(_mk_icmp("echo-reply", pkt["dst"], pkt["src"],
                                      ident=ic["id"], seq=ic["seq"]), None)
            return
        if pkt["ttl"] <= 1:
            self.drop(f"TTL expired for packet to {pkt['dst']}; sending ICMP time-exceeded")
            return self.forward(_mk_icmp("time-exceeded", ip, pkt["src"],
                                         ident=pkt["icmp"]["id"], seq=pkt["icmp"]["seq"]), None)
        pkt = copy.deepcopy(pkt)
        pkt["ttl"] -= 1
        self.forward(pkt, lg)

    def lookup(self, dst):
        d = ipaddress.ip_address(dst)
        best = None
        for lg in self.logical():
            n = ipaddress.ip_interface(f"{lg[2]}/{lg[3]}").network
            if d in n and (best is None or n.prefixlen > best[0]):
                best = (n.prefixlen, lg, dst)
        for net_cidr, nh in self.routes:
            n = ipaddress.ip_network(net_cidr, strict=False)
            if d in n and (best is None or n.prefixlen > best[0]):
                nhd = ipaddress.ip_address(nh)
                for lg in self.logical():
                    if nhd in ipaddress.ip_interface(f"{lg[2]}/{lg[3]}").network:
                        best = (n.prefixlen, lg, nh)
                        break
        return None if best is None else (best[1], best[2])

    def forward(self, pkt, ingress):
        is_error = pkt["icmp"]["type"] in ("time-exceeded", "dest-unreachable")
        res = self.lookup(pkt["dst"])
        if res is None:
            self.drop(f"no route to {pkt['dst']}")
            if ingress is not None and not is_error:
                self.forward(_mk_icmp("dest-unreachable", ingress[2], pkt["src"],
                                      ident=pkt["icmp"]["id"], seq=pkt["icmp"]["seq"]), None)
            return
        (i, v, ip, mask), nh = res
        if nh not in self.arp:
            self._arp_request(i, ip, i.mac, nh, v)
        mac = self.arp.get(nh)
        if not mac:
            self.drop(f"ARP for {nh} on {i.name}{'.' + str(v) if v else ''} got no reply")
            if ingress is not None and not is_error:
                self.forward(_mk_icmp("dest-unreachable", ingress[2], pkt["src"],
                                      ident=pkt["icmp"]["id"], seq=pkt["icmp"]["seq"]), None)
            return
        self.net.transmit(i, {"src": i.mac, "dst": mac, "vlan": v, "type": "IPv4",
                              "payload": pkt})


# ---------------------------------------------------------------- Network
class Network:
    def __init__(self):
        self.devices = {}
        self.links = []
        self.capture = []
        self._mac = 0
        self._id = 0
        self._tx = 0
        self._budget_hit = False

    # bookkeeping
    def new_mac(self):
        self._mac += 1
        return "00:1a:2b:%02x:%02x:%02x" % ((self._mac >> 16) & 255, (self._mac >> 8) & 255,
                                            self._mac & 255)

    def next_id(self):
        self._id += 1
        return self._id

    def begin_run(self):
        self._tx = 0
        self._budget_hit = False

    def clear_capture(self):
        self.capture.clear()

    # building
    def add_device(self, kind, name=None, x=0, y=0):
        cls = {"pc": PC, "switch": Switch, "router": Router}[kind]
        if name is None:
            base = {"pc": "PC", "switch": "SW", "router": "R"}[kind]
            n = 1
            while f"{base}{n}" in self.devices:
                n += 1
            name = f"{base}{n}"
        if name in self.devices:
            raise ValueError(f"A device named '{name}' already exists")
        d = cls(self, name, x, y)
        self.devices[name] = d
        return d

    def remove_device(self, name):
        d = self.devices[name]
        for i in d.ifaces.values():
            if i.link:
                self.disconnect(i.link)
        del self.devices[name]

    def rename(self, old, new):
        if new == old:
            return
        if new in self.devices:
            raise ValueError(f"A device named '{new}' already exists")
        d = self.devices.pop(old)
        d.name = new
        self.devices[new] = d

    def connect(self, ia, ib, cable="auto"):
        if ia.link or ib.link:
            raise ValueError("That interface already has a cable attached")
        if ia.dev is ib.dev:
            raise ValueError("Cannot connect a device to itself")
        lk = Link(ia, ib, "straight")
        if cable == "auto":
            lk.cable = "cross" if lk.needs_cross else "straight"
        else:
            lk.cable = cable
        ia.link = ib.link = lk
        self.links.append(lk)
        return lk

    def disconnect(self, lk):
        lk.a.link = lk.b.link = None
        if lk in self.links:
            self.links.remove(lk)

    # capture
    def log_drop(self, dev, why):
        self.capture.append({"n": len(self.capture) + 1, "kind": "drop",
                             "dev": dev.name, "reason": why})

    def transmit(self, iface, frame):
        peer = iface.peer
        if peer is None:
            return self.log_drop(iface.dev, f"{iface.name} is not connected")
        if not iface.link.ok:
            need = "crossover" if iface.link.needs_cross else "straight-through"
            return self.log_drop(
                iface.dev, f"link {iface.fullname} <-> {peer.fullname} is DOWN: "
                           f"wrong cable ({iface.link.cable}); needs {need}")
        self._tx += 1
        if self._tx > MAX_TX_PER_RUN:
            if not self._budget_hit:
                self._budget_hit = True
                self.log_drop(iface.dev, "frame limit exceeded - probable switching loop "
                                         "(this simulator has no Spanning Tree)")
            return
        self.capture.append({
            "n": len(self.capture) + 1, "kind": "tx",
            "src_dev": iface.dev.name, "src_if": iface.name,
            "dst_dev": peer.dev.name, "dst_if": peer.name,
            "frame": copy.deepcopy(frame), "info": frame_summary(frame)})
        peer.dev.receive(peer, frame)

    # --------------------------------------------------- diagnostics
    def owner_of(self, ip):
        for d in self.devices.values():
            if isinstance(d, PC) and d.ip == ip:
                return d
            if isinstance(d, Router) and ip in d.own_ips():
                return d
        return None

    def edge_vlan(self, pc):
        """VLAN a PC sits in, if directly attached to an access port of a switch."""
        p = pc.nic.peer
        if p is not None and p.dev.kind == "switch" and p.mode == "access":
            return p.vlan, p.fullname
        return None, None

    def diagnose(self, pc, dst):
        notes = []
        nic = pc.nic
        if not nic.ip or not nic.mask:
            return [f"{pc.name} has no IP address / subnet mask configured."]
        try:
            ipaddress.ip_address(dst)
        except ValueError:
            return [f"'{dst}' is not a valid IPv4 address."]
        if nic.link is None:
            return [f"{pc.name} eth0 is not connected to anything."]
        if not nic.link.ok:
            need = "crossover" if nic.link.needs_cross else "straight-through"
            notes.append(f"Cable between {nic.fullname} and {nic.peer.fullname} is wrong "
                         f"({nic.link.cable}); this connection needs a {need} cable, "
                         "so the link is down.")
        mynet = nic.network()
        same = ipaddress.ip_address(dst) in mynet
        target = self.owner_of(dst)
        if target is None:
            notes.append(f"No device in the topology owns the IP {dst}.")
        if not same:
            if not pc.gateway:
                notes.append(f"{dst} is outside {mynet} and {pc.name} has no default gateway.")
            elif ipaddress.ip_address(pc.gateway) not in mynet:
                notes.append(f"Default gateway {pc.gateway} is not inside {pc.name}'s own subnet "
                             f"{mynet}; the PC can never reach it.")
            elif self.owner_of(pc.gateway) is None:
                notes.append(f"Nothing in the topology owns the gateway address {pc.gateway}.")
            else:
                gw = self.owner_of(pc.gateway)
                v, port = self.edge_vlan(pc)
                if isinstance(gw, Router):
                    for (i, sv, ip, _) in gw.logical():
                        if ip == pc.gateway and v is not None and sv is not None and sv != v:
                            notes.append(f"{pc.name} is in VLAN {v} ({port}) but gateway {ip} "
                                         f"lives on VLAN {sv} (sub-interface of {gw.name}).")
        elif isinstance(target, PC):
            if target.nic.mask:
                tnet = target.nic.network()
                if ipaddress.ip_address(nic.ip) not in tnet:
                    notes.append(f"{pc.name} thinks {dst} is local, but {target.name}'s mask "
                                 f"puts {nic.ip} outside its subnet {tnet} (mask mismatch); "
                                 "the reply will go to a gateway instead of directly back.")
            v1, p1 = self.edge_vlan(pc)
            v2, p2 = self.edge_vlan(target)
            if v1 is not None and v2 is not None and v1 != v2:
                notes.append(f"{pc.name} is in VLAN {v1} ({p1}) and {target.name} is in VLAN {v2} "
                             f"({p2}). Different VLANs are separate broadcast domains: they need "
                             "different subnets plus a router (inter-VLAN routing).")
        return notes

    def recent_drop_reasons(self, since_n):
        seen, out = set(), []
        for r in self.capture[since_n:]:
            if r["kind"] == "drop" and r["reason"] not in seen:
                seen.add(r["reason"])
                out.append(f"{r['dev']}: {r['reason']}")
        return out

    # --------------------------------------------------- save / load
    def to_dict(self):
        devs = []
        for d in self.devices.values():
            e = {"kind": d.kind, "name": d.name, "x": d.x, "y": d.y, "ifaces": {}}
            for n, i in d.ifaces.items():
                e["ifaces"][n] = {"mac": i.mac, "ip": i.ip, "mask": i.mask, "mode": i.mode,
                                  "vlan": i.vlan,
                                  "trunk_vlans": sorted(i.trunk_vlans) if i.trunk_vlans else None,
                                  "subifs": {str(k): v for k, v in i.subifs.items()}}
            if isinstance(d, PC):
                e["gateway"] = d.gateway
            if isinstance(d, Router):
                e["routes"] = [list(r) for r in d.routes]
            if isinstance(d, Switch):
                e["vlans"] = {str(k): v for k, v in d.vlans.items()}
            devs.append(e)
        links = [{"a": [l.a.dev.name, l.a.name], "b": [l.b.dev.name, l.b.name],
                  "cable": l.cable} for l in self.links]
        return {"version": 1, "devices": devs, "links": links}

    @classmethod
    def from_dict(cls, data):
        net = cls()
        for e in data["devices"]:
            d = net.add_device(e["kind"], e["name"], e.get("x", 0), e.get("y", 0))
            for n, v in e["ifaces"].items():
                i = d.ifaces[n]
                i.mac, i.ip, i.mask = v["mac"], v["ip"], v["mask"]
                i.mode, i.vlan = v["mode"], v["vlan"]
                i.trunk_vlans = set(v["trunk_vlans"]) if v["trunk_vlans"] else None
                i.subifs = {int(k): list(x) for k, x in v["subifs"].items()}
            if isinstance(d, PC):
                d.gateway = e.get("gateway")
            if isinstance(d, Router):
                d.routes = [tuple(r) for r in e.get("routes", [])]
            if isinstance(d, Switch):
                d.vlans = {int(k): v for k, v in e.get("vlans", {"1": "default"}).items()}
        net._mac = 0
        for d in net.devices.values():
            for i in d.ifaces.values():
                net._mac = max(net._mac, int(i.mac.replace(":", "")[6:], 16))
        for l in data["links"]:
            a = net.devices[l["a"][0]].ifaces[l["a"][1]]
            b = net.devices[l["b"][0]].ifaces[l["b"][1]]
            net.connect(a, b, l["cable"])
        return net


# ---------------------------------------------------------------- sample
def sample_network():
    """Two VLANs (10, 20) on one switch + router-on-a-stick, plus a remote LAN
    behind a second router using a static route."""
    n = Network()
    r1 = n.add_device("router", "R1", 400, 55)
    r2 = n.add_device("router", "R2", 720, 55)
    sw = n.add_device("switch", "SW1", 400, 225)
    pc1 = n.add_device("pc", "PC1", 250, 345)
    pc2 = n.add_device("pc", "PC2", 400, 345)
    pc3 = n.add_device("pc", "PC3", 550, 345)
    pc4 = n.add_device("pc", "PC4", 880, 225)
    n.connect(sw.ifaces["Fa0/1"], r1.ifaces["Gi0/0"])
    n.connect(sw.ifaces["Fa0/2"], pc1.nic)
    n.connect(sw.ifaces["Fa0/3"], pc2.nic)
    n.connect(sw.ifaces["Fa0/4"], pc3.nic)
    n.connect(r1.ifaces["Gi0/1"], r2.ifaces["Gi0/0"])
    n.connect(r2.ifaces["Gi0/1"], pc4.nic)
    sw.set_trunk("Fa0/1")
    sw.set_access("Fa0/2", 10)
    sw.set_access("Fa0/3", 10)
    sw.set_access("Fa0/4", 20)
    r1.ifaces["Gi0/0"].subifs = {10: ["192.168.10.1", "255.255.255.0"],
                                 20: ["192.168.20.1", "255.255.255.0"]}
    r1.ifaces["Gi0/1"].ip, r1.ifaces["Gi0/1"].mask = "10.0.0.1", "255.255.255.252"
    r2.ifaces["Gi0/0"].ip, r2.ifaces["Gi0/0"].mask = "10.0.0.2", "255.255.255.252"
    r2.ifaces["Gi0/1"].ip, r2.ifaces["Gi0/1"].mask = "172.16.0.1", "255.255.255.0"
    r1.routes = [("172.16.0.0/24", "10.0.0.2")]
    r2.routes = [("192.168.10.0/24", "10.0.0.1"), ("192.168.20.0/24", "10.0.0.1")]
    for pc, ip, gw in ((pc1, "192.168.10.10", "192.168.10.1"),
                       (pc2, "192.168.10.11", "192.168.10.1"),
                       (pc3, "192.168.20.10", "192.168.20.1"),
                       (pc4, "172.16.0.10", "172.16.0.1")):
        pc.nic.ip, pc.nic.mask, pc.gateway = ip, "255.255.255.0", gw
    return n


def topology_from_plan(rows):
    """Turn a VLSM plan into a working router-on-a-stick topology:
    one VLAN + sub-interface + PC per subnet (max 11 subnets, one 12-port switch)."""
    import ipaddress as _ip
    n = Network()
    usable = [r for r in rows if r["usable"] >= 2][:SWITCH_PORTS - 1]
    r1 = n.add_device("router", "R1", 160, 60)
    sw = n.add_device("switch", "SW1", 420, 60)
    n.connect(sw.ifaces["Fa0/1"], r1.ifaces["Gi0/0"])
    sw.set_trunk("Fa0/1")
    for k, row in enumerate(usable):
        vlan = 10 * (k + 1)
        r1.ifaces["Gi0/0"].subifs[vlan] = [row["first"], row["mask"]]
        pc = n.add_device("pc", f"PC{k + 1}", 110 + (k % 6) * 150, 210 + (k // 6) * 110)
        pc.nic.ip = str(_ip.ip_address(row["first"]) + 1)
        pc.nic.mask, pc.gateway = row["mask"], row["first"]
        port = f"Fa0/{k + 2}"
        n.connect(sw.ifaces[port], pc.nic)
        sw.set_access(port, vlan)
        sw.vlans[vlan] = row["name"] or sw.vlans[vlan]
    return n
