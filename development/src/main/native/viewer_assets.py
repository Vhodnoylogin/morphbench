"""Build localized HTML resources from the 0.14 viewer. No Python in the installed app."""
import json
from pathlib import Path
import sys
from html import escape

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"application"))
from morphbench import MorphBench
from morphbench.gui.web import WebPage
from morphbench.common.i18n import use, t

folder=Path(sys.argv[1])
folder.mkdir(exist_ok=True,parents=True)
sdk=Path(__file__).resolve().parents[1]/"application/web/addon-sdk.js"
(folder/"addon-sdk.js").write_bytes(sdk.read_bytes())
for language in ("en","ru"):
    page=WebPage(MorphBench())
    use(language)
    data=page.payload()
    data["texts"]["modelInServe"]="Автономный просмотр" if language=="ru" else "Standalone viewer"
    data["settings"]["boneMinVertices"]=page.cfg["boneMinVertices"]
    for key in ("source","server","morphSource","summary"):
        assert data[key] is None
    html=page.assets.page({"__MB_LANG__":language,"__MB_TITLE__":"MorphBench",
        "__MB_HINT__":escape(t("page.hint")),"__MB_NOGL__":escape(t("page.noWebGL")),
        "__MB_DATA_ERROR__":escape(t("page.startupDataError"))})
    assert html.count("__MB_DATA__")==1
    (folder/f"{language}.html").write_text(html,encoding="utf8")
    (folder/f"{language}.json").write_text(json.dumps(data,ensure_ascii=False,separators=(",",":")),encoding="utf8")
