"""TN-LX — gerenciador de túneis SSH (port-forward)."""

__all__ = ["main"]


def main():
    """Keep the original entry point without loading Tk in headless clients."""
    from tnlx.main_window import main as launch

    return launch()
