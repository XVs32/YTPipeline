import signal
import sys

from waitress import serve

from ytpipeline import create_app
from ytpipeline.config import ConfigError, load_config


def main():
    try:
        config = load_config()
    except ConfigError as e:
        sys.exit(f"Configuration error: {e}")

    app = create_app(config)
    # SIGTERM (systemd, docker stop) must also reach the cleanup below.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    print(f"YTPipeline: http://{config.host}:{config.port}/")
    print(f"API token: {config.token}", flush=True)
    try:
        serve(app, host=config.host, port=config.port, threads=8)
    finally:
        app.extensions["jobs"].shutdown()


if __name__ == "__main__":
    main()
