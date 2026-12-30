"""TN-LX SSH tunnel manager."""

__all__ = ["main"]


def main():
    """Keep the original entry point without loading Tk in headless clients."""
    from tnlx.main_window import main as launch

    return launch()
