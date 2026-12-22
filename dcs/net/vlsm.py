"""VLSM / subnet planner (pure logic, no GUI)."""
import ipaddress


def host_bits_needed(hosts):
    """Smallest host-bit count h so that 2**h - 2 >= hosts."""
    h = 2
    while (2 ** h) - 2 < hosts:
        h += 1
    return h


def binary_dotted(addr):
    return ".".join(f"{int(o):08b}" for o in str(addr).split("."))


def describe_subnet(net, name="", needed=0):
    hosts = list(net.hosts()) if net.prefixlen < 31 else []
    first = hosts[0] if hosts else net.network_address
    last = hosts[-1] if hosts else net.broadcast_address
    usable = max(net.num_addresses - 2, 0)
    return {
        "name": name,
        "needed": needed,
        "network": str(net.network_address),
        "prefix": net.prefixlen,
        "cidr": str(net),
        "mask": str(net.netmask),
        "first": str(first),
        "last": str(last),
        "broadcast": str(net.broadcast_address),
        "usable": usable,
        "wasted": usable - needed,
        "network_bin": binary_dotted(net.network_address),
        "mask_bin": binary_dotted(net.netmask),
    }


def vlsm_plan(base_cidr, requirements):
    """Allocate subnets, largest requirement first.

    requirements: list of (name, hosts_needed)
    Returns (rows, summary). Raises ValueError if input is invalid or space runs out.
    """
    try:
        base = ipaddress.ip_network(base_cidr.strip(), strict=False)
    except ValueError as e:
        raise ValueError(f"Invalid base network: {e}")
    if base.version != 4:
        raise ValueError("Only IPv4 is supported")
    if not requirements:
        raise ValueError("Add at least one subnet requirement")
    reqs = []
    for name, hosts in requirements:
        if hosts < 1:
            raise ValueError(f"'{name}': host count must be at least 1")
        reqs.append((name, int(hosts)))
    reqs.sort(key=lambda r: -r[1])  # stable: ties keep input order

    cursor = int(base.network_address)
    end = int(base.broadcast_address)
    rows = []
    for name, hosts in reqs:
        h = host_bits_needed(hosts)
        size = 2 ** h
        # align cursor to block size
        if cursor % size:
            cursor += size - (cursor % size)
        if cursor + size - 1 > end:
            raise ValueError(
                f"Not enough address space in {base} for '{name}' ({hosts} hosts). "
                "Use a larger base network or reduce host counts.")
        net = ipaddress.ip_network((cursor, 32 - h))
        rows.append(describe_subnet(net, name, hosts))
        cursor += size
    total = base.num_addresses
    used = cursor - int(base.network_address)
    summary = {
        "base": str(base),
        "total_addresses": total,
        "allocated": used,
        "free": total - used,
        "utilization_pct": round(100.0 * used / total, 1),
    }
    return rows, summary
