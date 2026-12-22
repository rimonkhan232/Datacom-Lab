"""Running-config text and the HTML design report."""
import html
import datetime
from .engine import PC, Switch, Router
from .decode import proto_of


def device_config(d):
    L = [f"! {d.kind.upper()} {d.name}", f"hostname {d.name}"]
    if isinstance(d, PC):
        i = d.nic
        L += [f"interface eth0  (MAC {i.mac})", f" ip address {i.ip or 'unassigned'} {i.mask or ''}".rstrip(),
              f" default-gateway {d.gateway or 'unassigned'}"]
    elif isinstance(d, Switch):
        for v, name in sorted(d.vlans.items()):
            L.append(f"vlan {v}\n name {name}")
        for i in d.ifaces.values():
            if i.link is None and i.mode == "access" and i.vlan == 1:
                continue
            L.append(f"interface {i.name}")
            if i.mode == "trunk":
                L.append(" switchport mode trunk")
                if i.trunk_vlans:
                    L.append(" switchport trunk allowed vlan " + ",".join(map(str, sorted(i.trunk_vlans))))
            else:
                L += [" switchport mode access", f" switchport access vlan {i.vlan}"]
            if i.link:
                L.append(f" ! connected to {i.peer.fullname}  cable={i.link.cable}"
                         + ("" if i.link.ok else "  ** WRONG CABLE - LINK DOWN **"))
    elif isinstance(d, Router):
        for i in d.ifaces.values():
            if not i.ip and not i.subifs and i.link is None:
                continue
            L.append(f"interface {i.name}  (MAC {i.mac})")
            L.append(f" ip address {i.ip} {i.mask}" if i.ip else " no ip address")
            if i.link:
                L.append(f" ! connected to {i.peer.fullname}  cable={i.link.cable}"
                         + ("" if i.link.ok else "  ** WRONG CABLE - LINK DOWN **"))
            for v, (ip, m) in sorted(i.subifs.items()):
                L += [f"interface {i.name}.{v}", f" encapsulation dot1Q {v}", f" ip address {ip} {m}"]
        for net, nh in d.routes:
            L.append(f"ip route {net} {nh}")
    return "\n".join(L)


def build_report(net, plan=None, max_packets=80):
    e = html.escape
    out = ["<!doctype html><html><head><meta charset='utf-8'><title>NetSim Studio Report</title>",
           "<style>body{font-family:Segoe UI,Arial,sans-serif;max-width:1000px;margin:24px auto;color:#222}"
           "h1{color:#1f4e79}h2{border-bottom:2px solid #1f4e79;padding-bottom:4px;margin-top:30px}"
           "table{border-collapse:collapse;width:100%;font-size:13px}th,td{border:1px solid #bbb;padding:4px 7px;text-align:left}"
           "th{background:#1f4e79;color:#fff}pre{background:#f4f4f4;padding:10px;font-size:12px;overflow:auto}"
           ".drop{color:#b00020}</style></head><body>",
           "<h1>NetSim Studio - Network Design Report</h1>",
           f"<p>Generated {datetime.datetime.now():%Y-%m-%d %H:%M}</p>"]
    if plan:
        rows, s = plan
        out.append("<h2>1. VLSM Address Plan</h2>")
        out.append(f"<p>Base network <b>{e(s['base'])}</b> - {s['allocated']} of {s['total_addresses']} "
                   f"addresses allocated ({s['utilization_pct']}%).</p>")
        out.append("<table><tr><th>Subnet</th><th>Hosts needed</th><th>Network/CIDR</th><th>Mask</th>"
                   "<th>First</th><th>Last</th><th>Broadcast</th><th>Usable</th><th>Wasted</th></tr>")
        for r in rows:
            out.append("<tr>" + "".join(f"<td>{e(str(v))}</td>" for v in (
                r["name"], r["needed"], r["cidr"], r["mask"], r["first"], r["last"],
                r["broadcast"], r["usable"], r["wasted"])) + "</tr>")
        out.append("</table>")
    out.append("<h2>2. Topology</h2><table><tr><th>Device</th><th>Type</th><th>Interface</th>"
               "<th>Connected to</th><th>Cable</th><th>Status</th></tr>")
    for d in net.devices.values():
        for i in d.ifaces.values():
            if i.link:
                out.append(f"<tr><td>{e(d.name)}</td><td>{d.kind}</td><td>{e(i.name)}</td>"
                           f"<td>{e(i.peer.fullname)}</td><td>{i.link.cable}</td>"
                           f"<td>{'up' if i.link.ok else '<b class=drop>DOWN (wrong cable)</b>'}</td></tr>")
    out.append("</table><h2>3. Device Configurations</h2>")
    for d in net.devices.values():
        out.append(f"<h3>{e(d.name)}</h3><pre>{e(device_config(d))}</pre>")
    out.append("<h2>4. Packet Capture</h2>")
    recs = net.capture[:max_packets]
    if not recs:
        out.append("<p>No traffic has been captured yet.</p>")
    else:
        out.append("<table><tr><th>#</th><th>From</th><th>To</th><th>Proto</th><th>VLAN tag</th><th>Info</th></tr>")
        for r in recs:
            if r["kind"] == "drop":
                out.append(f"<tr class=drop><td>{r['n']}</td><td>{e(r['dev'])}</td><td></td><td>DROP</td><td></td>"
                           f"<td>{e(r['reason'])}</td></tr>")
            else:
                f = r["frame"]
                out.append(f"<tr><td>{r['n']}</td><td>{e(r['src_dev'])}:{e(r['src_if'])}</td>"
                           f"<td>{e(r['dst_dev'])}:{e(r['dst_if'])}</td><td>{proto_of(f)}</td>"
                           f"<td>{f['vlan'] if f['vlan'] is not None else '-'}</td><td>{e(r['info'])}</td></tr>")
        out.append("</table>")
        if len(net.capture) > max_packets:
            out.append(f"<p>(first {max_packets} of {len(net.capture)} records shown)</p>")
    out.append("</body></html>")
    return "\n".join(out)
