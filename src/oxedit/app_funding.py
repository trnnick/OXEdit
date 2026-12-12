"""Funding tab: countries (funding, activity, pacts), regions (activity), research score
and the month's rating. The last entry of each monthly list is the current month."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

from .widgets import SortItem, spin


def _last(lst, default=0):
    return int(lst[-1]) if lst else default


def _set_last(obj, key, v):
    lst = obj.get(key)
    if not lst:
        obj[key] = [int(v)]
    else:
        lst[-1] = int(v)


class FundingTabMixin:
    def _build_funding_tab(self):
        w = QWidget()
        v = QVBoxLayout(w)
        top = QHBoxLayout()
        top.addWidget(QLabel("Research score this month"))
        self.f_research = spin(-1_000_000, 1_000_000)
        self.f_research.valueChanged.connect(self._set_research_score)
        top.addWidget(self.f_research)
        top.addStretch()
        v.addLayout(top)
        self.f_summary = QLabel()
        self.f_summary.setTextFormat(Qt.RichText)
        self.f_summary.setWordWrap(True)
        v.addWidget(self.f_summary)
        h = QHBoxLayout()
        cbox = QGroupBox("Funding countries (this month)")
        cl = QVBoxLayout(cbox)
        self.f_countries = QTableWidget(0, 6)
        self.f_countries.setHorizontalHeaderLabels(["Country", "Funding ($)", "Last month", "X-COM activity",
                                                   "Alien activity", "Pact with aliens"])
        self.f_countries.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.f_countries.horizontalHeader().setStretchLastSection(True)
        self.f_countries.verticalHeader().setVisible(False)
        cl.addWidget(self.f_countries)
        h.addWidget(cbox, 3)
        rbox = QGroupBox("Regions (this month)")
        rl = QVBoxLayout(rbox)
        self.f_regions = QTableWidget(0, 3)
        self.f_regions.setHorizontalHeaderLabels(["Region", "X-COM activity", "Alien activity"])
        self.f_regions.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.f_regions.horizontalHeader().setStretchLastSection(True)
        self.f_regions.verticalHeader().setVisible(False)
        rl.addWidget(self.f_regions)
        h.addWidget(rbox, 2)
        v.addLayout(h, 1)
        hint = QLabel("At the end of the month the game rates you on X-COM minus alien activity (plus research) "
                      "and changes each country's funding from its own activity; countries with a pact stop "
                      "paying. Funding is per month; the total goes into your income.")
        hint.setWordWrap(True)
        hint.setStyleSheet("color: gray")
        v.addWidget(hint)
        self.funding_tab = w
        self.tabs.addTab(w, "Funding")

    def populate_funding(self):
        if not self.save:
            return
        st = self.save.state
        was = self._loading
        self._loading = True
        try:
            self.f_research.setValue(_last(st.get("researchScores")))
            countries = st.get("countries") or []
            t = self.f_countries
            t.setRowCount(0)
            t.setRowCount(len(countries))
            for r, c in enumerate(countries):
                t.setItem(r, 0, QTableWidgetItem(self.tr(c.get("type"))))
                fund = spin(0, 2_000_000_000)
                fund.setSingleStep(10000)
                fund.setGroupSeparatorShown(True)
                fund.setValue(_last(c.get("funding")))
                fund.valueChanged.connect(lambda v, c=c: self._set_country(c, "funding", v))
                t.setCellWidget(r, 1, fund)
                prev = c.get("funding") or []
                t.setItem(r, 2, SortItem(f"{int(prev[-2]):,}" if len(prev) > 1 else "", None))
                for col, key in ((3, "activityXcom"), (4, "activityAlien")):
                    sp = spin(0, 1_000_000)
                    sp.setValue(_last(c.get(key)))
                    sp.valueChanged.connect(lambda v, c=c, key=key: self._set_country(c, key, v))
                    t.setCellWidget(r, col, sp)
                pact = QCheckBox()
                pact.setChecked(bool(c.get("pact") or c.get("newPact")))
                pact.toggled.connect(lambda on, c=c: self._set_pact(c, on))
                t.setCellWidget(r, 5, pact)
            t.resizeColumnsToContents()
            regions = st.get("regions") or []
            t = self.f_regions
            t.setRowCount(0)
            t.setRowCount(len(regions))
            for r, g in enumerate(regions):
                t.setItem(r, 0, QTableWidgetItem(self.tr(g.get("type"))))
                for col, key in ((1, "activityXcom"), (2, "activityAlien")):
                    sp = spin(0, 1_000_000)
                    sp.setValue(_last(g.get(key)))
                    sp.valueChanged.connect(lambda v, g=g, key=key: self._set_country(g, key, v))
                    t.setCellWidget(r, col, sp)
            t.resizeColumnsToContents()
        finally:
            self._loading = was
        self._funding_summary()

    def _funding_summary(self):
        st = self.save.state
        regions = st.get("regions") or []
        xcom = sum(_last(g.get("activityXcom")) for g in regions) + _last(st.get("researchScores"))
        alien = sum(_last(g.get("activityAlien")) for g in regions)
        countries = st.get("countries") or []
        paying = [c for c in countries if not (c.get("pact") or c.get("newPact"))]
        total = sum(_last(c.get("funding")) for c in paying)
        pacts = [self.tr(c.get("type")) for c in countries if c.get("pact") or c.get("newPact")]
        score = xcom - alien
        col = "#2a2" if score >= 0 else "#d33"
        self.f_summary.setText(
            f"Month score so far: X-COM {xcom:,} − aliens {alien:,} = <b style='color:{col}'>{score:,}</b><br>"
            f"Total monthly funding: <b>${total:,}</b> from {len(paying)} countries"
            + (f"; pacts: {', '.join(pacts)}" if pacts else "")
            + f"<br>Funds now: ${self.save.funds:,}")

    def _set_country(self, obj, key, v):
        if self._loading:
            return
        _set_last(obj, key, v)
        self.touch()
        self._funding_summary()

    def _set_pact(self, c, on):
        if self._loading:
            return
        if on:
            c["pact"] = True
        else:
            c.pop("pact", None)
            c.pop("newPact", None)
        self.touch()
        self._funding_summary()

    def _set_research_score(self, v):
        if self._loading or not self.save:
            return
        _set_last(self.save.state, "researchScores", v)
        self.touch()
        self._funding_summary()
