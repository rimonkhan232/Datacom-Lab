"""Qt device-configuration dialogs for the network simulator."""
import ipaddress
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QLineEdit, QPushButton, QLabel,
                             QTableWidget, QTableWidgetItem, QHeaderView, QComboBox, QSpinBox, QMessageBox,
                             QGroupBox, QWidget)


def valid_ip(s):
    try:
        return ipaddress.ip_address(s.strip()).version == 4
    except ValueError:
        return False


def valid_mask(s):
    try:
        ipaddress.ip_network(f"0.0.0.0/{s.strip()}")
        return True
    except ValueError:
        return False


def _table(headers, height=130):
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
    t.verticalHeader().setVisible(False)
    t.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
    t.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
    t.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
    t.setMinimumHeight(height)
    return t


def _fill(t, rows):
    t.setRowCount(len(rows))
    for r, row in enumerate(rows):
        for c, v in enumerate(row):
            t.setItem(r, c, QTableWidgetItem(str(v)))


class _Base(QDialog):
    def __init__(self, page, dev, title, w=560, h=420):
        super().__init__(page)
        self.page, self.net, self.dev = page, page.net, dev
        self.setWindowTitle(title)
        self.resize(w, h)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(16, 14, 16, 14)
        self.lay.setSpacing(10)
        row = QHBoxLayout()
        row.addWidget(QLabel("Device name"))
        self.name = QLineEdit(dev.name)
        self.name.setMaximumWidth(220)
        row.addWidget(self.name)
        row.addStretch(1)
        self.lay.addLayout(row)

    def finish(self):
        done = QPushButton("Done")
        done.setObjectName("primary")
        done.clicked.connect(self.accept)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(done)
        self.lay.addLayout(row)

    def done(self, code):
        new = self.name.text().strip()
        if new and new != self.dev.name:
            try:
                self.net.rename(self.dev.name, new)
            except ValueError as e:
                QMessageBox.warning(self, "Rename", str(e))
        self.page.refresh()
        super().done(code)

    def err(self, title, msg):
        QMessageBox.warning(self, title, msg)


class PCDialog(_Base):
    def __init__(self, page, dev):
        super().__init__(page, dev, f"Configure {dev.name}", 420, 300)
        f = QFormLayout()
        self.ip = QLineEdit(dev.nic.ip or "")
        self.mask = QLineEdit(dev.nic.mask or "255.255.255.0")
        self.gw = QLineEdit(dev.gateway or "")
        f.addRow("IP address", self.ip)
        f.addRow("Subnet mask", self.mask)
        f.addRow("Default gateway", self.gw)
        f.addRow("MAC address", QLabel(dev.nic.mac))
        self.lay.addLayout(f)
        ap = QPushButton("Apply")
        ap.setObjectName("accent")
        ap.clicked.connect(self.apply)
        self.lay.addWidget(ap)
        self.lay.addStretch(1)
        self.finish()

    def apply(self):
        ip, mask, gw = self.ip.text().strip(), self.mask.text().strip(), self.gw.text().strip()
        if ip and not valid_ip(ip):
            return self.err("IP address", "Invalid IPv4 address.")
        if ip and not valid_mask(mask):
            return self.err("Subnet mask", "Invalid subnet mask (for example 255.255.255.0).")
        if gw and not valid_ip(gw):
            return self.err("Gateway", "Invalid gateway address.")
        self.dev.nic.ip, self.dev.nic.mask = (ip or None), (mask if ip else None)
        self.dev.gateway = gw or None
        self.page.refresh()


class SwitchDialog(_Base):
    def __init__(self, page, dev):
        super().__init__(page, dev, f"Configure {dev.name}", 680, 560)
        self.t = _table(["Port", "Connected to", "Mode", "Access VLAN", "Trunk allowed"], 250)
        self.lay.addWidget(self.t, 1)
        self.t.itemSelectionChanged.connect(self.pick)
        g = QGroupBox("Selected port")
        gl = QHBoxLayout(g)
        self.mode = QComboBox()
        self.mode.addItems(["access", "trunk"])
        self.vlan = QSpinBox()
        self.vlan.setRange(1, 4094)
        self.allowed = QLineEdit()
        self.allowed.setPlaceholderText("trunk VLANs, blank = all")
        ap = QPushButton("Apply to port")
        ap.setObjectName("accent")
        ap.clicked.connect(self.apply_port)
        for w in (QLabel("Mode"), self.mode, QLabel("VLAN"), self.vlan, self.allowed, ap):
            gl.addWidget(w)
        self.lay.addWidget(g)
        self.vl = QLabel()
        self.vl.setObjectName("muted")
        self.vl.setWordWrap(True)
        self.lay.addWidget(self.vl)
        self.finish()
        self.fill()

    def fill(self):
        rows = []
        for n, i in self.dev.ifaces.items():
            rows.append([n, i.peer.fullname if i.link else "", i.mode, i.vlan if i.mode == "access" else "-",
                         ("all" if i.trunk_vlans is None else ",".join(map(str, sorted(i.trunk_vlans))))
                         if i.mode == "trunk" else ""])
        cur = self.t.currentRow()
        _fill(self.t, rows)
        if cur >= 0:
            self.t.selectRow(cur)
        self.vl.setText("VLAN database:  " + "   ".join(f"{v} ({n})" for v, n in sorted(self.dev.vlans.items())))

    def pick(self):
        r = self.t.currentRow()
        if r < 0:
            return
        i = self.dev.ifaces[self.t.item(r, 0).text()]
        self.mode.setCurrentText(i.mode)
        self.vlan.setValue(i.vlan)
        self.allowed.setText("" if i.trunk_vlans is None else ",".join(map(str, sorted(i.trunk_vlans))))

    def apply_port(self):
        r = self.t.currentRow()
        if r < 0:
            return self.err("Port", "Select a port first.")
        port = self.t.item(r, 0).text()
        try:
            if self.mode.currentText() == "access":
                self.dev.set_access(port, self.vlan.value())
            else:
                vl = [int(x) for x in self.allowed.text().replace(" ", "").split(",") if x]
                if any(not 1 <= v <= 4094 for v in vl):
                    raise ValueError
                self.dev.set_trunk(port, vl)
        except ValueError:
            return self.err("VLAN", "VLAN IDs must be numbers from 1 to 4094.")
        self.fill()


class RouterDialog(_Base):
    def __init__(self, page, dev):
        super().__init__(page, dev, f"Configure {dev.name}", 720, 700)
        g = QGroupBox("Interfaces")
        gl = QVBoxLayout(g)
        self.it = _table(["Interface", "Connected to", "IP address", "Mask"], 120)
        self.it.itemSelectionChanged.connect(self.pick)
        gl.addWidget(self.it)
        r = QHBoxLayout()
        self.ip, self.mask = QLineEdit(), QLineEdit("255.255.255.0")
        self.ip.setPlaceholderText("IP address")
        b1, b2 = QPushButton("Set"), QPushButton("Clear IP")
        b1.setObjectName("accent")
        b1.clicked.connect(self.set_ip)
        b2.clicked.connect(self.clear_ip)
        for w in (self.ip, self.mask, b1, b2):
            r.addWidget(w)
        gl.addLayout(r)
        self.lay.addWidget(g)

        s = QGroupBox("802.1Q sub-interfaces (router-on-a-stick) on the selected interface")
        sl = QVBoxLayout(s)
        self.st = _table(["VLAN", "IP address", "Mask"], 90)
        sl.addWidget(self.st)
        r = QHBoxLayout()
        self.sv = QSpinBox()
        self.sv.setRange(1, 4094)
        self.sv.setValue(10)
        self.sip, self.smask = QLineEdit(), QLineEdit("255.255.255.0")
        self.sip.setPlaceholderText("IP address")
        b3, b4 = QPushButton("Add / update"), QPushButton("Remove selected")
        b3.setObjectName("accent")
        b3.clicked.connect(self.add_sub)
        b4.clicked.connect(self.del_sub)
        for w in (self.sv, self.sip, self.smask, b3, b4):
            r.addWidget(w)
        sl.addLayout(r)
        self.lay.addWidget(s)

        q = QGroupBox("Static routes")
        ql = QVBoxLayout(q)
        self.rt = _table(["Destination network (CIDR)", "Next hop"], 90)
        ql.addWidget(self.rt)
        r = QHBoxLayout()
        self.rn, self.rh = QLineEdit(), QLineEdit()
        self.rn.setPlaceholderText("172.16.0.0/24  (0.0.0.0/0 = default)")
        self.rh.setPlaceholderText("next hop IP")
        b5, b6 = QPushButton("Add route"), QPushButton("Remove selected")
        b5.setObjectName("accent")
        b5.clicked.connect(self.add_route)
        b6.clicked.connect(self.del_route)
        for w in (self.rn, self.rh, b5, b6):
            r.addWidget(w)
        ql.addLayout(r)
        self.lay.addWidget(q)
        self.finish()
        self.fill()

    def cur(self):
        r = self.it.currentRow()
        return self.dev.ifaces[self.it.item(r, 0).text()] if r >= 0 else None

    def fill(self):
        cur = self.it.currentRow()
        _fill(self.it, [[n, i.peer.fullname if i.link else "", i.ip or "", i.mask or ""] for n, i in self.dev.ifaces.items()])
        if cur >= 0:
            self.it.selectRow(cur)
        _fill(self.rt, [[n, nh] for n, nh in self.dev.routes])
        self.fill_subs()

    def fill_subs(self):
        i = self.cur()
        _fill(self.st, [[v, ip, m] for v, (ip, m) in sorted(i.subifs.items())] if i else [])

    def pick(self):
        i = self.cur()
        if i:
            self.ip.setText(i.ip or "")
            self.mask.setText(i.mask or "255.255.255.0")
        self.fill_subs()

    def set_ip(self):
        i = self.cur()
        if not i:
            return self.err("Interface", "Select an interface first.")
        if not valid_ip(self.ip.text()) or not valid_mask(self.mask.text()):
            return self.err("Interface", "Enter a valid IPv4 address and mask.")
        i.ip, i.mask = self.ip.text().strip(), self.mask.text().strip()
        self.fill()

    def clear_ip(self):
        i = self.cur()
        if i:
            i.ip = i.mask = None
            self.fill()

    def add_sub(self):
        i = self.cur()
        if not i:
            return self.err("Sub-interface", "Select an interface first.")
        if not valid_ip(self.sip.text()) or not valid_mask(self.smask.text()):
            return self.err("Sub-interface", "Enter a valid IPv4 address and mask.")
        i.subifs[self.sv.value()] = [self.sip.text().strip(), self.smask.text().strip()]
        self.fill_subs()

    def del_sub(self):
        i, r = self.cur(), self.st.currentRow()
        if i and r >= 0:
            i.subifs.pop(int(self.st.item(r, 0).text()), None)
            self.fill_subs()

    def add_route(self):
        try:
            n = ipaddress.ip_network(self.rn.text().strip(), strict=False)
        except ValueError:
            return self.err("Route", "Network must be CIDR, for example 172.16.0.0/24.")
        if not valid_ip(self.rh.text()):
            return self.err("Route", "Invalid next-hop address.")
        self.dev.routes.append((str(n), self.rh.text().strip()))
        self.fill()

    def del_route(self):
        r = self.rt.currentRow()
        if r >= 0:
            self.dev.routes.pop(r)
            self.fill()


def open_config(page, dev):
    {"pc": PCDialog, "switch": SwitchDialog, "router": RouterDialog}[dev.kind](page, dev).exec()
