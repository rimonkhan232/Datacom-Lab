import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def main():
    from PyQt6.QtWidgets import QApplication
    from dcs.ui import theme, fx
    from dcs.ui.main_window import MainWindow
    from dcs.ui.pages import build_pages

    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    theme.apply_palette(app)
    theme.mpl_style()
    app.setStyleSheet(theme.QSS)
    fx.install_button_animations(app)
    win = MainWindow(build_pages(), cover=True)
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
