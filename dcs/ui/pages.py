"""Builds the list of pages shown in the sidebar: (label, widget, icon key, group)."""


def build_pages():
    from .page_home import HomePage
    from .page_adc import ADCPage
    from .page_link import LinkPage
    from .page_mod import ModulationPage
    from .page_mux import MuxPage
    from .page_net import NetworkPage
    from .page_proto import ProtocolPage
    from .page_code import CodePage
    return [("Home", HomePage(), "home", "Overview"),
            ("1   A/D Conversion", ADCPage(), "adc", "Signals & links"),
            ("2   Digital Link Lab", LinkPage(), "link", "Signals & links"),
            ("3   Modulation Lab", ModulationPage(), "mod", "Signals & links"),
            ("4   Multiplexing Lab", MuxPage(), "mux", "Signals & links"),
            ("5   Network Designer", NetworkPage(), "net", "Networks"),
            ("6   Protocol Lab", ProtocolPage(), "proto", "Networks"),
            ("7   Code Lab", CodePage(), "code", "Programming")]
