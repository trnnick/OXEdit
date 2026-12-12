"""Help tab: the feature list (resources/features.md, the README's Features section) as a page
whose section titles are links to the tabs they describe."""
from __future__ import annotations

import html
import re
from pathlib import Path

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QTextBrowser

FEATURES = Path(__file__).resolve().parent / "resources" / "features.md"
ICON = Path(__file__).resolve().parent / "resources" / "oxedit.png"


def _inline(text: str) -> str:
    t = html.escape(text, quote=False)
    t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
    t = re.sub(r"\*(.+?)\*", r"<i>\1</i>", t)
    t = re.sub(r"`(.+?)`", r"<code>\1</code>", t)
    return t


def features_html(tab_names) -> str:
    """The small Markdown subset the feature list uses: ### titles, - bullets, paragraphs."""
    out, in_list = [], False
    for line in FEATURES.read_text(encoding="utf-8").splitlines():
        if line.startswith("- "):
            if not in_list:
                out.append("<ul>")
                in_list = True
            out.append(f"<li>{_inline(line[2:])}</li>")
            continue
        if in_list:
            out.append("</ul>")
            in_list = False
        if line.startswith("### "):
            title = line[4:].strip()
            tab = next((n for n in tab_names if title.startswith(n)), None)
            text = _inline(title)
            out.append(f"<h3><a href='tab:{tab}'>{text}</a></h3>" if tab else f"<h3>{text}</h3>")
        elif line.strip():
            out.append(f"<p>{_inline(line)}</p>")
    if in_list:
        out.append("</ul>")
    return "<h2>What each tab does</h2>" + "\n".join(out)


class HelpTabMixin:
    def _build_help_tab(self):
        self.help_view = QTextBrowser()
        self.help_view.setOpenLinks(False)
        self.help_view.anchorClicked.connect(self._help_link)
        self.help_tab = self.help_view
        self.tabs.addTab(self.help_view, QIcon(str(ICON)), "Help")
        self._fill_help()

    def _fill_help(self):
        names = [self.tabs.tabText(i) for i in range(self.tabs.count())]
        self.help_view.setHtml(features_html(names))

    def _help_link(self, url):
        name = url.toString().split(":", 1)[-1]
        for i in range(self.tabs.count()):
            if self.tabs.tabText(i) == name and self.tabs.isTabEnabled(i):
                self.tabs.setCurrentIndex(i)
                return
        self.statusBar().showMessage(f"The {name} tab is not available for this save.", 6000)
