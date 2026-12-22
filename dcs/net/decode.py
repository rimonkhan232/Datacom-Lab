"""Wireshark-style decoding of simulated frames."""
ICMP_CODES = {"echo-request": (8, "Echo (ping) request"), "echo-reply": (0, "Echo (ping) reply"),
              "time-exceeded": (11, "Time exceeded"), "dest-unreachable": (3, "Destination unreachable")}


def proto_of(frame):
    return "ARP" if frame["type"] == "ARP" else "ICMP"


def decode_frame(frame, n=None, src=None, dst=None):
    L = []
    if n is not None:
        L.append(f"Frame {n}: {src} -> {dst}")
    L.append("Ethernet II")
    L.append(f"    Destination : {frame['dst']}" + ("  (broadcast)" if frame["dst"] == "ff:ff:ff:ff:ff:ff" else ""))
    L.append(f"    Source      : {frame['src']}")
    if frame["vlan"] is not None:
        L.append("802.1Q Virtual LAN (trunk tag)")
        L.append(f"    VLAN ID     : {frame['vlan']}")
    L.append(f"    Type        : {'0x0806 (ARP)' if frame['type'] == 'ARP' else '0x0800 (IPv4)'}")
    p = frame["payload"]
    if frame["type"] == "ARP":
        L.append("Address Resolution Protocol")
        L.append(f"    Opcode      : {'1 (request)' if p['op'] == 'request' else '2 (reply)'}")
        L.append(f"    Sender      : {p['sender_mac']}  {p['sender_ip']}")
        L.append(f"    Target      : {p['target_mac']}  {p['target_ip']}")
    else:
        L.append("Internet Protocol Version 4")
        L.append(f"    Source      : {p['src']}")
        L.append(f"    Destination : {p['dst']}")
        L.append(f"    TTL         : {p['ttl']}")
        L.append("    Protocol    : ICMP (1)")
        code, text = ICMP_CODES[p["icmp"]["type"]]
        L.append("Internet Control Message Protocol")
        L.append(f"    Type        : {code} ({text})")
        if p["icmp"]["type"] in ("echo-request", "echo-reply"):
            L.append(f"    Identifier  : {p['icmp']['id']}")
            L.append(f"    Sequence    : {p['icmp']['seq']}")
    return "\n".join(L)
