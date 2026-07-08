"""Erzeugt docs/dokumentation.pdf (deutsche Projektdokumentation).

Aufruf:  uv run python docs/build_pdf.py

Backtest-Kennzahlen und der Equity-Curve-Chart werden aus backtest/
uebernommen, damit PDF und committete Ergebnisse konsistent bleiben.
Hinweis: fpdf2-Core-Fonts sind Latin-1 — deshalb bewusst keine
typografischen Sonderzeichen im Text.
"""

from __future__ import annotations

import json
from pathlib import Path

from fpdf import FPDF

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "backtest" / "results.json"
CHART = ROOT / "backtest" / "equity_curve.png"
OUT = ROOT / "docs" / "dokumentation.pdf"

BLUE = (64, 83, 211)
GREY = (90, 90, 90)


class Doc(FPDF):
    def header(self):
        if self.page_no() == 1:
            return
        self.set_font("helvetica", "I", 8)
        self.set_text_color(*GREY)
        self.cell(0, 6, "DCF Valuation Screener - Dokumentation", align="L")
        self.cell(0, 6, f"Seite {self.page_no()}", align="R",
                  new_x="LMARGIN", new_y="NEXT")
        self.ln(2)

    def h1(self, text: str):
        self.set_font("helvetica", "B", 16)
        self.set_text_color(*BLUE)
        self.multi_cell(0, 8, text, new_x="LMARGIN", new_y="NEXT")
        self.set_text_color(0, 0, 0)
        self.ln(2)

    def h2(self, text: str):
        self.ln(2)
        self.set_font("helvetica", "B", 12)
        self.set_text_color(*BLUE)
        self.multi_cell(0, 7, text, new_x="LMARGIN", new_y="NEXT")
        self.set_text_color(0, 0, 0)
        self.ln(1)

    def p(self, text: str):
        self.set_font("helvetica", "", 10)
        self.multi_cell(0, 5.2, text, new_x="LMARGIN", new_y="NEXT")
        self.ln(1.5)

    def formula(self, text: str):
        self.set_font("courier", "", 9.5)
        self.set_fill_color(243, 243, 248)
        self.multi_cell(0, 5.2, text, fill=True, new_x="LMARGIN", new_y="NEXT")
        self.ln(1.5)

    def bullet(self, text: str):
        self.set_font("helvetica", "", 10)
        x = self.get_x()
        self.cell(5, 5.2, "-")
        self.multi_cell(0, 5.2, text, new_x="LMARGIN", new_y="NEXT")
        self.set_x(x)
        self.ln(0.5)


def fmt_pct(x: float) -> str:
    return f"{x * 100:+.1f} %".replace(".", ",")


def build() -> Path:
    res = json.loads(RESULTS.read_text()) if RESULTS.exists() else None

    pdf = Doc(format="A4")
    pdf.set_auto_page_break(True, margin=18)
    pdf.set_margins(20, 16, 20)

    # ---------------------------------------------------------------- Titel
    pdf.add_page()
    pdf.ln(40)
    pdf.set_font("helvetica", "B", 26)
    pdf.set_text_color(*BLUE)
    pdf.multi_cell(0, 12, "DCF Valuation Screener", align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.set_text_color(0, 0, 0)
    pdf.set_font("helvetica", "", 13)
    pdf.multi_cell(0, 8, "Aktien-Screening mit Discounted-Cashflow-Bewertung\n"
                         "Methodik, Bedienung, Backtest und Grenzen des Modells", align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(10)
    pdf.set_font("helvetica", "I", 10)
    pdf.set_text_color(*GREY)
    pdf.multi_cell(0, 6,
                   "Open-Source-Projekt - github.com/OhneisB/DCF-Valuation-Screener\n"
                   "Stand: Juli 2026", align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(60)
    pdf.set_text_color(160, 30, 30)
    pdf.set_font("helvetica", "B", 11)
    pdf.multi_cell(0, 6,
                   "Wichtiger Hinweis: Dieses Projekt dient ausschliesslich Lehr- und "
                   "Forschungszwecken. Es ist KEINE Anlageberatung und keine Empfehlung "
                   "zum Kauf oder Verkauf von Wertpapieren.", align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.set_text_color(0, 0, 0)

    # ------------------------------------------------------------ 1 Einfuehrung
    pdf.add_page()
    pdf.h1("1. Einführung: Warum DCF?")
    pdf.p("Der Preis einer Aktie ist das, was man bezahlt - der Wert ist das, was man "
          "bekommt. Die Discounted-Cashflow-Methode (DCF) versucht, diesen inneren Wert "
          "zu schätzen: Ein Unternehmen ist so viel wert wie die Summe aller künftigen "
          "freien Zahlungsströme, abgezinst auf heute. Zukünftiges Geld ist weniger wert "
          "als heutiges, weil es unsicher ist und weil Kapital Opportunitätskosten hat.")
    pdf.p("Dieser Screener automatisiert eine DCF-Bewertung für ganze Aktienuniversen "
          "(Standard: S&P 500), sortiert die Ergebnisse nach der Sicherheitsmarge "
          "(Margin of Safety) und prüft die Strategie in einem Point-in-Time-Backtest. "
          "Alle Formeln, Annahmen und Schwächen sind in dieser Dokumentation und im "
          "Code offen dokumentiert.")

    # ------------------------------------------------------------ 2 FCFF
    pdf.h1("2. DCF-Theorie")
    pdf.h2("2.1 Free Cash Flow to the Firm (FCFF)")
    pdf.p("Bewertet wird der Free Cash Flow to the Firm: der Zahlungsstrom, der nach "
          "operativen Kosten, Steuern und Investitionen (Capex) allen Kapitalgebern "
          "(Eigen- und Fremdkapital) zur Verfügung steht. Er ist schwerer manipulierbar "
          "als der Buchgewinn, denn Abschreibungstricks oder Periodenabgrenzungen "
          "ändern am tatsächlichen Geldfluss wenig. Praktisch approximiert der Screener "
          "FCFF als operativen Cashflow minus Investitionen, wie ihn Yahoo Finance als "
          "'Free Cash Flow' ausweist.")
    pdf.formula("FCFF = operativer Cashflow - Investitionen (Capex)")
    pdf.p("Als Ausgangsbasis der Projektion dient der Median der letzten drei "
          "Geschäftsjahre. Der Median glättet Einmaleffekte (z. B. "
          "Working-Capital-Schwankungen), ohne einen echten Trend so stark zu "
          "verwässern wie ein langer Durchschnitt.")

    pdf.h2("2.2 Zwei-Stufen-Modell mit Wachstums-Fade")
    pdf.p("Stufe 1 projiziert den FCFF über N = 5 Jahre. Das Anfangswachstum g1 wird "
          "aus den historischen Wachstumsraten von FCF und Umsatz geschätzt (Mittel "
          "beider CAGRs, begrenzt auf -5 % bis +25 %). Da hohes Wachstum nicht ewig "
          "anhält, sinkt die Wachstumsrate linear von g1 auf das Terminalwachstum gT "
          "('Fade'):")
    pdf.formula("FCFF_t = FCFF_Basis * Produkt(1 + g_i)  fuer i = 1..t\n"
                "g_i    = linear von g1 (Jahr 1) bis gT (Jahr N)")

    pdf.h2("2.3 Kapitalkosten: WACC und CAPM")
    pdf.p("Abgezinst wird mit den gewichteten durchschnittlichen Kapitalkosten (WACC). "
          "Die Eigenkapitalkosten kommen aus dem Capital Asset Pricing Model (CAPM): "
          "risikofreier Zins plus Beta mal Aktienrisikoprämie. Der risikofreie Zins ist "
          "die Rendite 10-jähriger US-Staatsanleihen und wird live von FRED (Serie "
          "DGS10) geladen; die Risikoprämie ist konfigurierbar (Standard 4,5 %). Beta "
          "stammt aus Yahoo Finance und wird auf [0,4; 2,5] begrenzt, die "
          "Kapitalstruktur aus der Bilanz (Marktkapitalisierung als Eigenkapital, "
          "Buchwert der Schulden als Fremdkapital).")
    pdf.formula("k_e  = r_f + Beta * ERP\n"
                "k_d  = Zinsaufwand / Gesamtschulden   (begrenzt auf [r_f; r_f + 8 pp])\n"
                "WACC = E/(D+E) * k_e  +  D/(D+E) * k_d * (1 - Steuersatz)")

    pdf.h2("2.4 Terminal Value: Gordon Growth mit hartem Cap")
    pdf.p("Nach der expliziten Phase wird der Restwert als ewige Rente mit konstantem "
          "Wachstum gT berechnet (Gordon-Growth-Modell). Der Terminal Value dominiert "
          "typischerweise 60-80 % des Gesamtwerts - er ist der empfindlichste Hebel der "
          "ganzen Bewertung. Deshalb erzwingt der Screener Disziplin: gT wird hart auf "
          "den risikofreien Zins begrenzt (kein Unternehmen wächst dauerhaft schneller "
          "als die Volkswirtschaft) und bleibt mindestens 0,5 Prozentpunkte unter dem "
          "WACC, damit die Formel definiert bleibt:")
    pdf.formula("gT   = min(gT_Konfiguration, r_f, WACC - 0,5 pp)   <- harter Cap\n"
                "TV_N = FCFF_N * (1 + gT) / (WACC - gT)")

    pdf.h2("2.5 Vom Unternehmenswert zum fairen Aktienkurs")
    pdf.formula("EV        = Summe_t [ FCFF_t / (1+WACC)^t ]  +  TV_N / (1+WACC)^N\n"
                "Equity    = EV - Nettoverschuldung  (Schulden - Kasse)\n"
                "Fair Value= Equity / Aktienanzahl\n"
                "MoS       = 1 - Kurs / Fair Value")
    pdf.p("Die Margin of Safety (MoS) ist das zentrale Ranking-Kriterium des Screeners: "
          "+25 % bedeutet, der Kurs liegt ein Viertel unter dem geschätzten fairen Wert.")

    # ------------------------------------------------------------ 3 Screener
    pdf.add_page()
    pdf.h1("3. Wie der Screener rechnet")
    pdf.p("Ablauf pro Aktie: (1) Fundamentaldaten laden (FCF-Historie, Umsatz, "
          "Nettoverschuldung, Aktienanzahl, Beta, Steuersatz), (2) Filter anwenden, "
          "(3) WACC berechnen, (4) Zwei-Stufen-DCF rechnen, (5) nach Margin of Safety "
          "sortieren. Filter (alle konfigurierbar):")
    pdf.bullet("Mindestlänge der FCF-Historie (Standard: 4 Geschäftsjahre),")
    pdf.bullet("Mindestanzahl Jahre mit positivem FCF (Standard: 3),")
    pdf.bullet("Mindest-Marktkapitalisierung (Standard: 2 Mrd. USD).")
    pdf.p("Aktien mit negativem Basis-FCF sind per DCF nicht sinnvoll bewertbar und "
          "werden übersprungen. Aufrufe: 'dcf AAPL' für die Einzelbewertung, "
          "'dcf screen --universe sp500 --min-mos 0.25' für den Screen, Ausgabe als "
          "Konsolentabelle, CSV und Markdown-Report.")

    pdf.h2("3.1 Sensitivitätsmatrix lesen")
    pdf.p("Die Matrix variiert den WACC um +/- 1,5 Prozentpunkte (Zeilen) und das "
          "Terminalwachstum um +/- 1,0 Prozentpunkte (Spalten) und zeigt den fairen "
          "Wert je Kombination. Grüne Zellen liegen über dem aktuellen Kurs, rote "
          "darunter. Lesart: Ist eine Aktie nur in der 'billigsten' Ecke (niedriger "
          "WACC, hohes Wachstum) grün, hängt die Unterbewertung an optimistischen "
          "Annahmen. Robuste Kandidaten sind über weite Teile der Matrix grün. Zellen, "
          "in denen der WACC zu nah am Wachstum läge, bleiben leer.")

    pdf.h2("3.2 Monte-Carlo-Perzentile lesen")
    pdf.p("Der Monte-Carlo-Modus zieht 10.000 Szenarien: Anfangswachstum g1 ~ "
          "Normal(g1; 3 pp), nachhaltige FCF-Marge als Skalierungsfaktor ~ Normal(1; "
          "15 %) und Terminalwachstum ~ Normal(gT; 0,5 pp), weiterhin hart am "
          "risikofreien Zins gedeckelt. Ergebnis ist eine Verteilung fairer Werte, "
          "berichtet als Perzentile P5/P25/Median/P75/P95 plus P(unterbewertet) = "
          "Anteil der Szenarien mit fairem Wert über dem Kurs.")
    pdf.bullet("P5: Auch in pessimistischen Szenarien ist die Aktie mindestens so viel wert.")
    pdf.bullet("Breites Intervall P25-P75 = assumption-sensitiv; schmal = robuste Schätzung.")
    pdf.bullet("P(unterbewertet) nahe 100 %: Unterbewertung übersteht auch schwache Szenarien.")

    # ------------------------------------------------------------ 4 Backtest
    pdf.add_page()
    pdf.h1("4. Backtest")
    pdf.h2("4.1 Methodik (Point-in-Time)")
    pdf.p("Simuliert wird: An 8 halbjährlichen Stichtagen (letzte 4 Jahre) läuft der "
          "Screener mit ausschliesslich damals verfügbaren Daten; gekauft werden die "
          "Top 20 nach Margin of Safety, gleichgewichtet, Haltedauer 6 Monate, dann "
          "Rebalancing. Benchmark ist der S&P-500-ETF SPY. Drei Regeln verhindern "
          "Look-Ahead-Bias (im Code in backtest.py dokumentiert):")
    pdf.bullet("Abschlüsse gelten erst 90 Tage nach Geschäftsjahresende als verfügbar "
               "(Publikationsverzug). Ein Bericht per 31.12.2023 ist am 15.01.2024 "
               "unsichtbar, ab ca. 31.03.2024 sichtbar.")
    pdf.bullet("Der Screener sieht nur Kurse bis zum Stichtag; eingestiegen wird zum "
               "ersten Schlusskurs am oder nach dem Stichtag.")
    pdf.bullet("Der risikofreie Zins wird je Stichtag historisch korrekt gesetzt.")
    pdf.p("Kennzahlen: Gesamtrendite, CAGR, maximaler Drawdown, Sharpe Ratio "
          "(annualisiert, Tagesrenditen abzüglich risikofreiem Zins) und Hit Rate "
          "(Anteil der Positionen, die SPY im jeweiligen Halbjahr schlagen).")

    pdf.h2("4.2 Ergebnisse")
    pdf.set_text_color(160, 30, 30)
    pdf.set_font("helvetica", "B", 10)
    pdf.multi_cell(0, 5.2,
                   "Achtung: Die im Repository committeten Ergebnisse stammen aus dem "
                   "deterministischen SYNTHETISCHEN Demo-Datensatz, weil die "
                   "Build-Umgebung keinen Zugriff auf Marktdaten hatte. Sie belegen die "
                   "Funktionsfähigkeit der Pipeline - NICHT die reale Performance der "
                   "Strategie. Mit Netzzugang liefert 'uv run dcf backtest' echte Daten.", new_x="LMARGIN", new_y="NEXT")
    pdf.set_text_color(0, 0, 0)
    pdf.ln(2)

    if res:
        s, b = res["strategy"], res["benchmark"]
        rows = [
            ("Gesamtrendite", fmt_pct(s["total_return"]), fmt_pct(b["total_return"])),
            ("CAGR", fmt_pct(s["cagr"]), fmt_pct(b["cagr"])),
            ("Max. Drawdown", fmt_pct(s["max_drawdown"]), fmt_pct(b["max_drawdown"])),
            ("Sharpe Ratio", f"{s['sharpe']:.2f}", f"{b['sharpe']:.2f}"),
            ("Hit Rate vs. SPY", f"{res['hit_rate'] * 100:.0f} %", "-"),
        ]
        pdf.set_font("helvetica", "B", 10)
        pdf.set_fill_color(230, 233, 248)
        pdf.cell(70, 7, f"Kennzahl ({res['start']} bis {res['end']})", fill=True, border=1)
        pdf.cell(45, 7, "Strategie", fill=True, border=1, align="R")
        pdf.cell(45, 7, "SPY", fill=True, border=1, align="R",
                 new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("helvetica", "", 10)
        for name, sv, bv in rows:
            pdf.cell(70, 6.5, name, border=1)
            pdf.cell(45, 6.5, sv, border=1, align="R")
            pdf.cell(45, 6.5, bv, border=1, align="R", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(4)

    if CHART.exists():
        pdf.image(str(CHART), w=165)
        pdf.set_font("helvetica", "I", 8.5)
        pdf.set_text_color(*GREY)
        pdf.multi_cell(0, 4.5, "Equity Curve der Strategie vs. SPY inkl. Drawdown "
                               "(synthetische Demo-Daten). Der unrealistisch kleine "
                               "Drawdown der Strategie entsteht, weil die synthetischen "
                               "Kurspfade unabhängig sind und sich im 20-Titel-Korb "
                               "wegdiversifizieren; echte Aktien teilen einen "
                               "Marktfaktor.", new_x="LMARGIN", new_y="NEXT")
        pdf.set_text_color(0, 0, 0)

    # ------------------------------------------------------------ 5 Annahmen
    pdf.add_page()
    pdf.h1("5. Annahmen und Schwächen (ehrliche Liste)")
    pdf.h2("5.1 Modellannahmen")
    pdf.bullet("Basis-FCF = Median der letzten 3 Geschäftsjahre.")
    pdf.bullet("Anfangswachstum = Mittel aus FCF- und Umsatz-CAGR, begrenzt auf [-5 %; +25 %].")
    pdf.bullet("Linearer Wachstums-Fade über 5 Jahre; Terminalwachstum 2,5 %, hart "
               "gedeckelt auf min(r_f, WACC - 0,5 pp).")
    pdf.bullet("Aktienrisikoprämie 4,5 % (konfigurierbar); Beta begrenzt auf [0,4; 2,5].")
    pdf.bullet("Konstanter WACC über die gesamte Projektion; Nettoverschuldung zu Buchwerten.")
    pdf.bullet("Keine Mid-Year-Konvention, keine Verwässerung durch Aktienoptionen (SBC).")

    pdf.h2("5.2 Daten- und Backtest-Schwächen")
    pdf.bullet("SURVIVORSHIP BIAS (gravierend): Das Universum ist die HEUTIGE "
               "S&P-500-Liste (Wikipedia bzw. statischer Snapshot). Absteiger und "
               "Pleitefirmen fehlen an vergangenen Stichtagen - der Backtest wird "
               "dadurch systematisch geschönt. Saubere Studien brauchen historische "
               "Indexzusammensetzungen (kommerzielle Daten).")
    pdf.bullet("Yahoo liefert nur ca. 4-5 Jahresabschlüsse; '5-10 Jahre FCF-Historie' "
               "ist mit der Gratisquelle nur teilweise erreichbar, an frühen "
               "Backtest-Stichtagen entsprechend weniger.")
    pdf.bullet("Aktienanzahl und Beta sind nur aktuell verfügbar und werden auch für "
               "vergangene Stichtage verwendet (leichter Bias).")
    pdf.bullet("Committete Backtest-Ergebnisse basieren auf synthetischen Demo-Daten "
               "(siehe 4.2).")
    pdf.bullet("Keine Transaktionskosten, Steuern, Slippage; Kauf zum Schlusskurs.")
    pdf.bullet("Datenqualität bei Yahoo schwankt; nicht parsebare Titel werden "
               "übersprungen und geloggt.")

    pdf.h2("5.3 Disclaimer")
    pdf.p("Dieses Projekt ist ein Lern- und Forschungswerkzeug. Die Ergebnisse sind "
          "modellbasierte Schätzungen mit grossen Fehlerbalken und stellen keine "
          "Anlageberatung, Finanzanalyse oder Empfehlung im Sinne des WpHG oder "
          "vergleichbarer Regelwerke dar. Vergangene oder simulierte Wertentwicklung "
          "ist kein Indikator für zukünftige Ergebnisse. Jede Anlageentscheidung "
          "erfolgt auf eigenes Risiko.")

    OUT.parent.mkdir(exist_ok=True)
    pdf.output(str(OUT))
    return OUT


if __name__ == "__main__":
    path = build()
    print(f"PDF geschrieben: {path}")
