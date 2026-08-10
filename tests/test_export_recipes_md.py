import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "export_recipes_md.py"


class ExportRecipesTest(unittest.TestCase):
    def create_fixture(self, database):
        connection = sqlite3.connect(database)
        connection.executescript(
            """
            CREATE TABLE Sud (
                ID INTEGER PRIMARY KEY, Sudname TEXT NOT NULL, Sudnummer INTEGER,
                Kategorie TEXT, Status INTEGER, Braudatum DATETIME, Menge REAL,
                WuerzemengeVorHopfenseihen REAL, erg_Sudhausausbeute REAL,
                Kochdauer INTEGER, Kommentar TEXT
            );
            CREATE TABLE Malzschuettung (
                ID INTEGER PRIMARY KEY, SudID INTEGER, Name TEXT, Prozent REAL,
                erg_Menge REAL, Farbe REAL, Potential REAL, pH REAL
            );
            CREATE TABLE Hopfengaben (
                ID INTEGER PRIMARY KEY, SudID INTEGER, Name TEXT, Prozent REAL,
                Zeit INTEGER, erg_Menge REAL, Alpha REAL, Pellets INTEGER, Vorderwuerze INTEGER
            );
            CREATE TABLE Hefegaben (
                ID INTEGER PRIMARY KEY, SudID INTEGER, Name TEXT, Menge INTEGER,
                Zugegeben INTEGER, ZugabeNach INTEGER
            );
            CREATE TABLE Maischplan (
                ID INTEGER PRIMARY KEY, SudID INTEGER, Typ INTEGER, Name TEXT,
                TempWasser REAL, AnteilWasser REAL, TempMalz REAL, AnteilMalz REAL,
                TempRast REAL, DauerRast INTEGER, AnteilMaische REAL, TempExtra1 REAL,
                DauerExtra1 INTEGER, TempExtra2 REAL, DauerExtra2 INTEGER
            );
            CREATE TABLE Hauptgaerverlauf (
                ID INTEGER PRIMARY KEY, SudID INTEGER, Zeitstempel DATETIME,
                Restextrakt REAL, Alc REAL, Temp REAL, Bemerkung TEXT
            );
            CREATE TABLE Schnellgaerverlauf (
                ID INTEGER PRIMARY KEY, SudID INTEGER, Zeitstempel DATETIME,
                Restextrakt REAL, Alc REAL, Temp REAL, Bemerkung TEXT
            );
            CREATE TABLE Nachgaerverlauf (
                ID INTEGER PRIMARY KEY, SudID INTEGER, Zeitstempel DATETIME,
                Druck REAL, Temp REAL, CO2 REAL, Bemerkung TEXT
            );
            CREATE TABLE Wasseraufbereitung (
                ID INTEGER PRIMARY KEY, SudID INTEGER, Name TEXT, Menge REAL,
                Einheit INTEGER, Faktor REAL, Restalkalitaet REAL
            );
            """
        )
        connection.executemany(
            "INSERT INTO Sud VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (1, "Older Ale", 41, "Ale", 1, "2025-01-01", 20, 22, 72, 60, "Older note"),
                (2, "Amber & [Ale]", 42, "Special", 3, "2025-02-01", 21, 23, 75, 70, "<p>Fresh <strong>&amp; bright</strong></p><ul><li>Dry hop</li></ul><script>alert(1)</script>"),
                (3, "Tapped Ale", 43, "Ale", 2, "2025-01-15", 20, 22, 72, 60, "Tapping"),
            ],
        )
        connection.executemany(
            "INSERT INTO Sud VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (number, f"Archive {number}", number, "Ale", 1, "2024-01-01", 20, 22, 72, 60, "")
                for number in range(4, 25)
            ],
        )
        connection.execute("ALTER TABLE Sud ADD COLUMN erg_S_Gesamt REAL")
        connection.execute("UPDATE Sud SET erg_S_Gesamt = 6.875436305166494 WHERE ID = 2")
        connection.executescript(
            """
            ALTER TABLE Sud ADD COLUMN SW REAL;
            ALTER TABLE Sud ADD COLUMN Nachisomerisierungszeit INTEGER;
            ALTER TABLE Sud ADD COLUMN WuerzemengeKochende REAL;
            ALTER TABLE Sud ADD COLUMN JungbiermengeAbfuellen REAL;
            ALTER TABLE Sud ADD COLUMN erg_Preis REAL;
            ALTER TABLE Sud ADD COLUMN Sudhausausbeute REAL;
            ALTER TABLE Sud ADD COLUMN Vergaerungsgrad REAL;
            ALTER TABLE Sud ADD COLUMN Verdampfungsrate REAL;
            ALTER TABLE Sud ADD COLUMN CO2 REAL;
            ALTER TABLE Sud ADD COLUMN KostenWasserStrom REAL;
            ALTER TABLE Sud ADD COLUMN erg_Farbe REAL;
            ALTER TABLE Sud ADD COLUMN TemperaturJungbier REAL;
            ALTER TABLE Sud ADD COLUMN Speisemenge REAL;
            ALTER TABLE Sud ADD COLUMN erg_Alkohol REAL;
            ALTER TABLE Sud ADD COLUMN AusbeuteIgnorieren INTEGER;
            ALTER TABLE Sud ADD COLUMN MerklistenID INTEGER;
            ALTER TABLE Sud ADD COLUMN VerschneidungAbfuellen REAL;
            ALTER TABLE Sud ADD COLUMN TemperaturKarbonisierung REAL;
            ALTER TABLE Sud ADD COLUMN RestalkalitaetSoll REAL;
            ALTER TABLE Sud ADD COLUMN highGravityFaktor REAL;
            ALTER TABLE Sud ADD COLUMN berechnungsArtHopfen INTEGER;
            ALTER TABLE Sud ADD COLUMN SchnellgaerprobeAktiv INTEGER;
            ALTER TABLE Sud ADD COLUMN MengeHefestarter REAL;
            ALTER TABLE Sud ADD COLUMN SWHefestarter REAL;
            ALTER TABLE Sud ADD COLUMN Erstellt DATETIME;
            ALTER TABLE Sud ADD COLUMN Gespeichert DATETIME;
            ALTER TABLE Sud ADD COLUMN SWSchnellgaerprobe REAL;
            ALTER TABLE Sud ADD COLUMN erg_EffektiveAusbeute REAL;
            ALTER TABLE Sud ADD COLUMN ReifungStart DATETIME;
            ALTER TABLE Sud ADD COLUMN VerduennungAnstellen REAL;
            ALTER TABLE Sud ADD COLUMN Spunden INTEGER;
            ALTER TABLE Sud ADD COLUMN Reifezeit INTEGER;
            ALTER TABLE Sud ADD COLUMN WuerzemengeAnstellen REAL;
            ALTER TABLE Sud ADD COLUMN WuerzemengeKochbeginn REAL;
            ALTER TABLE Sud ADD COLUMN SWKochbeginn REAL;
            ALTER TABLE Sud ADD COLUMN SWKochende REAL;
            ALTER TABLE Sud ADD COLUMN SWAnstellen REAL;
            ALTER TABLE Sud ADD COLUMN SWJungbier REAL;
            """
        )
        connection.execute(
            """
            UPDATE Sud SET SW = 12, Nachisomerisierungszeit = 10,
                WuerzemengeKochende = 22.5, JungbiermengeAbfuellen = 20,
                erg_Preis = 0.56, Sudhausausbeute = 65,
                Vergaerungsgrad = 70, Verdampfungsrate = 3, CO2 = 5,
                KostenWasserStrom = 3, erg_Farbe = 6.45, TemperaturJungbier = 20,
                Speisemenge = 0, erg_Alkohol = 5.2, AusbeuteIgnorieren = 1,
                MerklistenID = 7, VerschneidungAbfuellen = 2, TemperaturKarbonisierung = 12,
                RestalkalitaetSoll = 1, highGravityFaktor = 0, berechnungsArtHopfen = 1,
                SchnellgaerprobeAktiv = 1, MengeHefestarter = 0, SWHefestarter = 0,
                Erstellt = '2025-01-01T12:00:00', Gespeichert = '2025-01-02T12:00:00',
                SWSchnellgaerprobe = 4, erg_EffektiveAusbeute = 62.5,
                ReifungStart = '2024-12-31T12:00:00', VerduennungAnstellen = 0.5,
                Spunden = 1, Reifezeit = 2, WuerzemengeAnstellen = 21,
                WuerzemengeKochbeginn = 24, SWKochbeginn = 11,
                SWKochende = 12, SWAnstellen = 13, SWJungbier = 4
            WHERE ID = 2
            """
        )
        connection.execute("UPDATE Sud SET erg_Alkohol = 0 WHERE ID = 3")
        connection.execute(
            "INSERT INTO Malzschuettung VALUES (1, 2, 'Pale Malt', 100, 4.5, 7, 80, 5.5)"
        )
        connection.execute(
            "INSERT INTO Hopfengaben VALUES (1, 2, 'Citra', 100, 60, 25, 12.5, 1, 0)"
        )
        connection.execute(
            "INSERT INTO Hefegaben VALUES (1, 2, 'US-05', 1, 1, 0)"
        )
        connection.execute(
            "INSERT INTO Maischplan VALUES (1, 2, 0, 'Saccharification', 0, 0, 0, 0, 66, 60, 0, 0, 0, 0, 0)"
        )
        connection.execute(
            "INSERT INTO Hauptgaerverlauf VALUES (1, 2, '2025-02-02', 4, 5, 20, 'hidden')"
        )
        connection.execute(
            "INSERT INTO Schnellgaerverlauf VALUES (1, 2, '2025-02-02', 4, 5, 20, 'hidden')"
        )
        connection.execute(
            "INSERT INTO Nachgaerverlauf VALUES (1, 2, '2025-02-02', 1, 20, 5, 'hidden')"
        )
        connection.execute(
            "INSERT INTO Wasseraufbereitung VALUES (1, 2, 'Acid', 1, 5, -1, -5)"
        )
        connection.commit()
        connection.close()

    def run_export(self, database, output, extra=()):
        return subprocess.run(
            [sys.executable, str(SCRIPT), str(database), "--output-dir", str(output), *extra],
            check=True,
            capture_output=True,
            text=True,
        )

    def test_generates_linked_markdown_and_beerxml(self):
        with tempfile.TemporaryDirectory() as temporary:
            temporary = Path(temporary)
            database = temporary / "brews.sqlite"
            self.create_fixture(database)
            minimal = temporary / "minimal"
            explicit = temporary / "explicit"

            self.run_export(database, minimal)
            self.run_export(
                database,
                explicit,
                ("--table", "Sud", "--columns", "Sudnummer,Sudname,Braudatum,Kategorie", "--order-by", "Sudnummer"),
            )

            overview = (minimal / "sude.md").read_text(encoding="utf-8")
            self.assertEqual(overview, (explicit / "sude.md").read_text(encoding="utf-8"))
            self.assertIn("Meine Sude:", overview)
            self.assertEqual(overview.count("](./sud-"), 24)
            self.assertIn("[Archive 24](./sud-24-24/)", overview)
            self.assertLess(overview.index("Tapped Ale"), overview.index("Amber & \\[Ale\\]"))
            self.assertLess(overview.index("Amber & \\[Ale\\]"), overview.index("Older Ale"))
            self.assertIn("[Amber & \\[Ale\\]](./sud-42-2/)", overview)

            detail = (minimal / "sude" / "sud-42-2" / "index.md").read_text(encoding="utf-8")
            self.assertTrue(detail.startswith('---\ntitle: "Amber & [Ale]"\ndate: 2025-02-01\ntags: [ "sud" ]\n---\n'))
            self.assertLess(detail.index("BeerXML herunterladen"), detail.index("- **Kategorie:**"))
            self.assertNotIn("| Feld | Wert |", detail)
            self.assertIn("- **CO2:** 5 g/m³", detail)
            self.assertNotIn("KostenWasserStrom", detail)
            self.assertNotIn("erg\\_", detail)
            self.assertIn("- **TemperaturJungbier:** 20 °C", detail)
            self.assertNotIn("Speisemenge", detail)
            self.assertIn("- **TemperaturKarbonisierung:** 12 °C", detail)
            self.assertNotIn("AusbeuteIgnorieren", detail)
            self.assertNotIn("MerklistenID", detail)
            self.assertNotIn("VerschneidungAbfuellen", detail)
            self.assertNotIn("RestalkalitaetSoll", detail)
            self.assertNotIn("VerduennungAnstellen", detail)
            self.assertNotIn("WuerzemengeAnstellen", detail)
            self.assertNotIn("highGravityFaktor", detail)
            self.assertNotIn("berechnungsArtHopfen", detail)
            self.assertNotIn("SchnellgaerprobeAktiv", detail)
            self.assertNotIn("MengeHefestarter", detail)
            self.assertNotIn("SWHefestarter", detail)
            self.assertNotIn("Erstellt", detail)
            self.assertNotIn("Gespeichert", detail)
            self.assertNotIn("SWSchnellgaerprobe", detail)
            self.assertNotIn("ReifungStart", detail)
            self.assertNotIn("Spunden", detail)
            self.assertNotIn("Sudnummer", detail)
            self.assertIn("- **Status:** ausgetrunken", detail)
            tapped_detail = (minimal / "sude" / "sud-43-3" / "index.md").read_text(encoding="utf-8")
            self.assertIn("- **Status:** abgefüllt", tapped_detail)
            self.assertNotIn("erg_Alkohol", tapped_detail)
            self.assertIn("- **Braudatum:** 01.02.2025", detail)
            self.assertIn("- **Menge:** 21 L", detail)
            self.assertIn("- **SW:** 12 °P", detail)
            self.assertIn("- **Kochdauer:** 70 min", detail)
            self.assertIn("- **Nachisomerisierungszeit:** 10 min", detail)
            self.assertIn("- **WuerzemengeKochbeginn:** 24 L", detail)
            self.assertIn("- **WuerzemengeKochende:** 22.5 L", detail)
            self.assertIn("- **WuerzemengeVorHopfenseihen:** 23 L", detail)
            self.assertLess(
                detail.index("WuerzemengeKochbeginn"),
                detail.index("WuerzemengeVorHopfenseihen"),
            )
            self.assertLess(
                detail.index("WuerzemengeVorHopfenseihen"),
                detail.index("WuerzemengeKochende"),
            )
            self.assertLess(
                detail.index("WuerzemengeVorHopfenseihen"),
                detail.index("JungbiermengeAbfuellen"),
            )
            self.assertLess(detail.index("SWKochbeginn"), detail.index("SWKochende"))
            self.assertLess(detail.index("SWKochende"), detail.index("SWAnstellen"))
            self.assertLess(detail.index("SWAnstellen"), detail.index("SWJungbier"))
            self.assertNotIn("erg_Preis", detail)
            self.assertIn("- **Sudhausausbeute:** 65 %", detail)
            self.assertIn("- **Vergaerungsgrad:** 70 %", detail)
            self.assertIn("- **Reifezeit:** 2 Wo.", detail)
            self.assertIn("- **Verdampfungsrate:** 3 L/min", detail)
            self.assertIn("## Kommentar", detail)
            self.assertGreater(detail.index("## Kommentar"), detail.index("## Maischplan"))
            self.assertIn("Fresh **& bright**", detail)
            self.assertIn("- Dry hop", detail)
            self.assertNotIn("<p>", detail)
            self.assertNotIn("alert(1)", detail)
            self.assertIn("| Pale Malt | 100 % |", detail)
            self.assertIn("| Citra | 12.5 IBU | 100 % | 60 min |", detail)
            self.assertIn("| Saccharification | 66 °C | 60 min |", detail)
            self.assertIn("## Malzschüttung", detail)
            self.assertIn("| Name | Prozent |", detail)
            self.assertIn("| Name | Alpha | Prozent | Zeit |", detail)
            self.assertIn("| Name | TempRast | DauerRast |", detail)
            self.assertNotIn("erg_Menge", detail)
            self.assertNotIn("## Hauptgärverlauf", detail)
            self.assertNotIn("## Schnellgärverlauf", detail)
            self.assertNotIn("## Nachgärverlauf", detail)
            self.assertNotIn("## Wasseraufbereitung", detail)
            self.assertIn("BeerXML herunterladen", detail)

            xml_path = minimal / "sude" / "sud-42-2" / "sud-42-2.xml"
            self.assertFalse((minimal / "sude" / "sud-42-2.md").exists())
            self.assertFalse((minimal / "sude" / "sud-42-2.xml").exists())
            root = ET.parse(xml_path).getroot()
            recipes = root.findall("RECIPE")
            self.assertEqual(len(recipes), 1)
            self.assertEqual(recipes[0].findtext("NAME"), "Amber & [Ale]")
            self.assertEqual(recipes[0].findtext("BREWER"), "kleiner-brauhelfer-2")
            self.assertEqual(recipes[0].findtext("BATCH_SIZE"), "21.0")
            self.assertEqual(recipes[0].findtext("STYLE/NAME"), "Special")
            self.assertEqual(recipes[0].findtext("HOPS/HOP/AMOUNT"), "0.025")
            self.assertEqual(recipes[0].findtext("FERMENTABLES/FERMENTABLE/TYPE"), "Grain")
            self.assertEqual(recipes[0].findtext("MASH/MASH_STEPS/MASH_STEP/TYPE"), "Infusion")
            self.assertEqual(recipes[0].findtext("MASH/MASH_STEPS/MASH_STEP/STEP_TIME"), "60")


if __name__ == "__main__":
    unittest.main()
