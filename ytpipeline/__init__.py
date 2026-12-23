from flask import Flask

from .api import api, pages
from .config import Config
from .jobs import JobManager
from .storage import Storage
from .ytdlp import YtDlp


def create_app(config: Config) -> Flask:
    app = Flask(__name__)
    app.json.ensure_ascii = False
    app.config["MAX_CONTENT_LENGTH"] = 1024 * 1024
    app.config["YTP"] = config

    ytdlp = YtDlp(config)
    storage = Storage(config)
    app.extensions["ytdlp"] = ytdlp
    app.extensions["storage"] = storage
    app.extensions["jobs"] = JobManager(
        ytdlp, storage, config.workers, config.work_dir)
    ytdlp.start_auto_update()

    app.register_blueprint(api)
    app.register_blueprint(pages)
    return app
