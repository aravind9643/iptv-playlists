"""Copy tools/bhoomtv/rules.json into playlist-builder.user.js, so the browser builder and
organize-playlist.py always group channels the same way.

Usage:  python tools/bhoomtv/sync-builder-rules.py      (run after editing rules.json, then reinstall the userscript)
"""
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
rules = json.load(open(os.path.join(HERE, "rules.json"), encoding="utf-8"))
rules = {k: v for k, v in rules.items() if not k.startswith("_")}      # drop help text
rules["epg"] = {k: v for k, v in rules.get("epg", {}).items() if not k.startswith("_")}

path = os.path.join(HERE, "playlist-builder.user.js")
src = open(path, encoding="utf-8").read()
block = "  // RULES-START\n  const RULES = " + json.dumps(rules, ensure_ascii=False) + ";\n  // RULES-END"
new, n = re.subn(r"  // RULES-START\n.*?\n  // RULES-END", lambda _: block, src, flags=re.S)
if n != 1:
    raise SystemExit("RULES-START/RULES-END markers not found in playlist-builder.user.js")
if new != src:
    open(path, "w", encoding="utf-8", newline="\n").write(new)
    print("Builder rules updated from rules.json - reinstall/update the userscript in Tampermonkey.")
else:
    print("Builder rules already up to date.")
