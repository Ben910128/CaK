"""Build the self-contained assisted-review prototype from the advanced fixture only."""

from pathlib import Path
from tempfile import TemporaryDirectory
import json
import shutil

from cak.agent import Agent

HERE = Path(__file__).resolve().parent
CAMPAIGN = "deposit/campaign1"


def sample():
    # Use a clean temporary workspace so personal reviews and edits are never distributed.
    with TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        for entry in ("source", "metadata"):
            shutil.copytree(HERE / "advanced" / entry, tmp / entry, symlinks=True)
        shutil.copy2(HERE / "advanced/config.json", tmp / "config.json")
        app = Agent(tmp)
        try:
            x = app.inspect(CAMPAIGN)
            return dict(
                campaign=CAMPAIGN,
                preview=x["preview"],
                attrs=x["report"]["attributes"],
                nodes=x["result"]["nodes"],
                steps=x["result"]["steps"],
            )
        finally:
            app.close()


def build():
    web = HERE / "web"
    css = (web / "ground.css").read_text(encoding="utf8")
    js = (web / "ground.js").read_text(encoding="utf8")
    data = json.dumps(sample(), ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")
    path = HERE / "Ground-Truth-METRIC_WAN.html"
    path.write_text(
        """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; base-uri 'none'">
<title>METRIC_WAN · Ground Truth 审核台</title><style>body{margin:0}
"""
        + css
        + """</style></head><body><main id="root"></main>
<script id="snapshot" type="application/json">"""
        + data
        + """</script>
<script>"""
        + js
        + """
CaKGround.start(document.querySelector('#root'),JSON.parse(document.querySelector('#snapshot').textContent),{demo:location.hash!=='#review'})
</script></body></html>""",
        encoding="utf8",
    )
    return path


if __name__ == "__main__":
    print(build())
