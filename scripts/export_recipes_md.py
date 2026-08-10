#!/usr/bin/env python3
"""Export recent Kleiner Brauhelfer brews as Hugo Markdown and BeerXML."""

import argparse
import json
import os
import re
import sqlite3
import tempfile
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET

DEFAULT_COLUMNS = "Sudnummer,Sudname,Braudatum,Kategorie"
CHILD_TABLES = (
    ("Malzschuettung", "Malzschüttung"),
    ("Hopfengaben", "Hopfengaben"),
    ("Hefegaben", "Hefegaben"),
    ("WeitereZutatenGaben", "Weitere Zutaten"),
    ("Maischplan", "Maischplan"),
    ("Bewertungen", "Bewertungen"),
    ("Tags", "Tags"),
)
COMPACT_CHILD_COLUMNS = {
    "Malzschüttung": ("Name", "Prozent"),
    "Hopfengaben": ("Name", "Alpha", "Prozent", "Zeit"),
    "Hefegaben": ("Name", "Menge"),
    "Weitere Zutaten": ("Name", "Menge", "Zeitpunkt"),
    "Maischplan": ("Name", "TempRast", "DauerRast"),
}


def present(value):
    return value is not None and value != ""


def quote_identifier(identifier):
    return '"' + identifier.replace('"', '""') + '"'


def table_columns(connection, table):
    tables = {
        row[0]
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        )
    }
    if table not in tables:
        raise ValueError(f"Table does not exist: {table}")
    return [row[1] for row in connection.execute(f"PRAGMA table_info({quote_identifier(table)})")]


def checked_identifiers(connection, table, columns, order_by):
    available = table_columns(connection, table)
    unknown = [column for column in columns + [order_by] if column not in available]
    if unknown:
        raise ValueError(f"Unknown column(s) in {table}: {', '.join(unknown)}")
    missing = [column for column in ("ID", "Status") if column not in available]
    if missing:
        raise ValueError(f"Table {table} is missing required column(s): {', '.join(missing)}")
    return available


def format_date(value):
    if not present(value):
        return ""
    try:
        return datetime.fromisoformat(str(value)).strftime("%d.%m.%Y")
    except (TypeError, ValueError):
        return str(value)


def front_matter_date(value):
    if not present(value):
        return None
    try:
        return datetime.fromisoformat(str(value)).date().isoformat()
    except (TypeError, ValueError):
        return None

def format_detail_value(key, value, is_sud=False):
    timestamp_fields = ("datum", "zeitstempel", "erstellt", "gespeichert", "reifungstart")
    if not present(value):
        return value
    if key == "Status":
        return {1: "gebraut", 2: "abgefüllt", 3: "ausgetrunken"}.get(value, str(value))
    if any(field in key.lower() for field in timestamp_fields):
        text = str(value)
        try:
            parsed = datetime.fromisoformat(text)
        except ValueError:
            return value
        return parsed.strftime("%d.%m.%Y %H:%M" if "T" in text or " " in text else "%d.%m.%Y")
    formatted = f"{value:.2f}".rstrip("0").rstrip(".") if isinstance(value, float) else str(value)
    lower_key = key.lower()
    if is_sud and key == "Menge":
        unit = "L"
    elif key.startswith("SW"):
        unit = "°P"
    elif key.startswith("Wuerzemenge") or "biermenge" in lower_key or key == "Speisemenge":
        unit = "L"
    elif key in {"Kochdauer", "Nachisomerisierungszeit", "Zeit", "DauerRast"}:
        unit = "min"
    elif key == "Reifezeit":
        unit = "Wo."
    elif key in {"TemperaturJungbier", "TemperaturKarbonisierung", "TempRast"}:
        unit = "°C"
    elif key == "CO2":
        unit = "g/m³"
    elif key == "erg_Farbe":
        unit = "EBC"
    elif key in {"erg_Alkohol", "erg_EffektiveAusbeute"} or "sudhausausbeute" in lower_key or "vergaerungsgrad" in lower_key or key == "Prozent":
        unit = "%"
    elif key == "Alpha":
        unit = "IBU"
    elif "preis" in lower_key or key == "KostenWasserStrom":
        unit = "EUR"
    elif key == "Verdampfungsrate":
        unit = "L/min"
    else:
        unit = None
    return f"{formatted} {unit}" if unit else formatted


def escape_markdown(value):
    escaped = str(value).replace("\\", "\\\\")
    for character in "|[]()_*`<>#":
        escaped = escaped.replace(character, f"\\{character}")
    return escaped




def markdown_text(value):
    return escape_markdown(value).replace("\r\n", "<br>").replace("\n", "<br>")


class MarkdownHTMLParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.links = []
        self.ignored_depth = 0

    def newline(self, count=1):
        if self.parts and not self.parts[-1].endswith("\n" * count):
            self.parts.append("\n" * count)

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style"}:
            self.ignored_depth += 1
            return
        if self.ignored_depth:
            return
        if tag in {"p", "div"}:
            self.newline(2)
        elif tag == "br":
            self.newline()
        elif tag in {"ul", "ol"}:
            self.newline(2)
        elif tag == "li":
            self.newline()
            self.parts.append("- ")
        elif tag in {"strong", "b"}:
            self.parts.append("**")
        elif tag in {"em", "i"}:
            self.parts.append("*")
        elif tag == "a":
            href = dict(attrs).get("href", "")
            scheme = urlsplit(href).scheme.lower()
            safe_href = href if scheme in {"http", "https", "mailto"} else None
            self.links.append(safe_href)
            if safe_href:
                self.parts.append("[")

    def handle_endtag(self, tag):
        if tag in {"script", "style"}:
            self.ignored_depth = max(0, self.ignored_depth - 1)
            return
        if self.ignored_depth:
            return
        if tag in {"p", "div", "ul", "ol"}:
            self.newline(2)
        elif tag in {"strong", "b"}:
            self.parts.append("**")
        elif tag in {"em", "i"}:
            self.parts.append("*")
        elif tag == "a" and self.links:
            href = self.links.pop()
            if href:
                self.parts.append("](" + href.replace("\\", "%5C").replace(")", "%29") + ")")

    def handle_data(self, data):
        if not self.ignored_depth:
            self.parts.append(escape_markdown(data))


def is_html(value):
    return isinstance(value, str) and bool(re.search(r"<[A-Za-z!/][^>]*>", value))


def html_to_markdown(value):
    parser = MarkdownHTMLParser()
    parser.feed(value)
    parser.close()
    return re.sub(r"\n{3,}", "\n\n", "".join(parser.parts)).strip()


def safe_basename(sud_id, sudnummer):
    number = "" if sudnummer is None else str(sudnummer)
    safe_number = "".join(char if char.isascii() and char.isalnum() else "-" for char in number)
    safe_number = safe_number.strip("-") or "ohne-nummer"
    return f"sud-{safe_number}-{int(sud_id)}"


def inside(root, path):
    resolved = path.resolve()
    try:
        resolved.relative_to(root)
    except ValueError as error:
        raise ValueError(f"Output path escapes output directory: {path}") from error
    return resolved


def atomic_write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        "wb", dir=path.parent, prefix=f".{path.name}.", delete=False
    ) as temporary:
        temporary.write(content)
        temporary_name = temporary.name
    os.replace(temporary_name, path)


def load_selected_brews(connection, table, columns, order_by):
    available = checked_identifiers(connection, table, columns, order_by)
    select_columns = columns + ([] if "ID" in columns else ["ID"])
    quoted_columns = ", ".join(quote_identifier(column) for column in select_columns)
    secondary_order = ", " + quote_identifier("Sudnummer") + " DESC" if "Sudnummer" in available else ""
    query = (
        f"SELECT {quoted_columns} FROM {quote_identifier(table)} "
        f"WHERE {quote_identifier('Status')} >= ? "
        f"ORDER BY {quote_identifier(order_by)} DESC{secondary_order}"
    )
    return connection.execute(query, (1,)).fetchall(), select_columns


def load_children(connection, sud_id):
    children = {}
    for table, label in CHILD_TABLES:
        try:
            columns = table_columns(connection, table)
        except ValueError:
            continue
        if "SudID" not in columns:
            continue
        order = quote_identifier("ID") if "ID" in columns else quote_identifier("SudID")
        rows = connection.execute(
            f"SELECT * FROM {quote_identifier(table)} WHERE {quote_identifier('SudID')} = ? ORDER BY {order}",
            (sud_id,),
        ).fetchall()
        if rows:
            children[label] = rows
    return children


def load_hop_catalog(connection):
    try:
        columns = table_columns(connection, "Hopfen")
    except ValueError:
        return {}
    required = {"Name", "Alpha", "Pellets", "Typ"}
    if not required.issubset(columns):
        return {}
    return {
        row["Name"]: row
        for row in connection.execute('SELECT "Name", "Alpha", "Pellets", "Typ" FROM "Hopfen"')
    }


def render_overview(columns, recipes, table_is_sud):
    lines = ["---", 'title: "Sude"', "---", "", "Meine Sude:", ""]
    lines.append("| " + " | ".join(columns) + " |")
    lines.append("| " + " | ".join(["---"] * len(columns)) + " |")
    for recipe in recipes:
        row = []
        basename = safe_basename(recipe["ID"], recipe["Sudnummer"] if "Sudnummer" in columns else None)
        for column in columns:
            value = format_date(recipe[column]) if column.lower() == "braudatum" else recipe[column]
            rendered = markdown_text(value) if present(value) else ""
            if table_is_sud and column.lower() == "sudname" and present(value):
                rendered = f"[{rendered}](./{basename}/)"
            row.append(rendered)
        lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines) + "\n"


def render_field_table(row, excluded=(), is_sud=False):
    fields = [
        (key, value)
        for key, value in zip(row.keys(), row)
        if key not in excluded and present(value) and not is_html(value)
    ]
    if not fields:
        return []
    lines = ["| Feld | Wert |", "| --- | --- |"]
    lines.extend(
        f"| {markdown_text(key)} | {markdown_text(format_detail_value(key, value, is_sud))} |"
        for key, value in fields
    )
    return lines


def render_field_list(row, excluded=(), is_sud=False, grouped_sequences=()):
    fields = [
        (key, value)
        for key, value in zip(row.keys(), row)
        if key not in excluded and present(value) and not is_html(value)
    ]
    for grouped_keys in grouped_sequences:
        group_order = {key: index for index, key in enumerate(grouped_keys)}
        grouped = [(key, value) for key, value in fields if key in group_order]
        if not grouped:
            continue
        grouped.sort(key=lambda item: group_order[item[0]])
        first_index = next(index for index, (key, _) in enumerate(fields) if key in group_order)
        fields = [
            *fields[:first_index],
            *grouped,
            *[(key, value) for key, value in fields[first_index:] if key not in group_order],
        ]
    return [
        f"- **{markdown_text(key)}:** {markdown_text(format_detail_value(key, value, is_sud))}"
        for key, value in fields
    ]


def render_html_fields(row, heading_level, excluded=(), included=None):
    lines = []
    for key, value in zip(row.keys(), row):
        if (
            key in excluded
            or included is not None and key not in included
            or not present(value)
            or not is_html(value)
        ):
            continue
        rendered = html_to_markdown(value)
        if rendered:
            lines.extend(["", f"{'#' * heading_level} {markdown_text(key)}", "", rendered])
    return lines


def render_compact_section(label, rows):
    columns = COMPACT_CHILD_COLUMNS[label]
    lines = [f"## {label}", "", "| " + " | ".join(columns) + " |"]
    lines.append("| " + " | ".join(["---"] * len(columns)) + " |")
    for row in rows:
        values = []
        for column in columns:
            value = format_detail_value(column, row_value(row, column))
            values.append(markdown_text(value) if present(value) else "")
        lines.append("| " + " | ".join(values) + " |")
    return lines


def render_detail(sud, children, basename):
    name = sud["Sudname"] or f"Sud {sud['Sudnummer']}"
    brew_date = front_matter_date(row_value(sud, "Braudatum"))
    excluded_sud_fields = {
        "ID",
        "Sudname",
        "Sudnummer",
        "Erstellt",
        "Gespeichert",
        "SWSchnellgaerprobe",
        "RestalkalitaetSoll",
        "AusbeuteIgnorieren",
        "MerklistenID",
        "VerschneidungAbfuellen",
        "KostenWasserStrom",
        "berechnungsArtHopfen",
        "SchnellgaerprobeAktiv",
        "BemerkungWasseraufbereitung",
        "Spunden",
        "ReifungStart",
        "VerduennungAnstellen",
        "WuerzemengeAnstellen",
    }
    for key in dict(sud):
        if key.startswith("erg_"):
            excluded_sud_fields.add(key)
    for field in ("highGravityFaktor", "Speisemenge", "MengeHefestarter", "SWHefestarter"):
        if row_value(sud, field) == 0:
            excluded_sud_fields.add(field)
    deferred_html_fields = {"Kommentar", "BemerkungAbfuellen"}
    lines = [
        "---",
        f"title: {json.dumps(str(name), ensure_ascii=False)}",
        *( [f"date: {brew_date}"] if brew_date else [] ),
        'tags: [ "sud" ]',
        "---",
        "",
        f"[BeerXML herunterladen]({basename}.xml)",
        "",
    ]
    lines.extend(
        render_field_list(
            sud,
            excluded=excluded_sud_fields,
            is_sud=True,
            grouped_sequences=(
                (
                    "WuerzemengeKochbeginn",
                    "WuerzemengeVorHopfenseihen",
                    "WuerzemengeKochende",
                    "JungbiermengeAbfuellen",
                ),
                (
                    "SWKochbeginn",
                    "SWKochende",
                    "SWAnstellen",
                    "SWJungbier",
                ),
            ),
        )
    )
    lines.extend(render_html_fields(sud, 2, excluded=excluded_sud_fields | deferred_html_fields))
    for label, rows in children.items():
        if label in COMPACT_CHILD_COLUMNS:
            lines.extend(["", *render_compact_section(label, rows)])
            continue
        lines.extend(["", f"## {label}", ""])
        for index, row in enumerate(rows, start=1):
            multiple_rows = len(rows) > 1
            if multiple_rows:
                lines.extend([f"### {label} {index}", ""])
            lines.extend(render_field_table(row, excluded=("ID", "SudID")))
            lines.extend(render_html_fields(row, 4 if multiple_rows else 3, excluded=("ID", "SudID")))
            lines.append("")
    lines.extend(
        render_html_fields(
            sud,
            2,
            excluded=excluded_sud_fields,
            included=deferred_html_fields,
        )
    )
    return "\n".join(lines).rstrip() + "\n"


def xml_text(parent, tag, value):
    if present(value):
        ET.SubElement(parent, tag).text = str(value)


def row_value(row, key, default=None):
    if row is None:
        return default
    try:
        return row[key]
    except (IndexError, KeyError):
        return default


def add_hop(group, item, use, time, catalog_hop=None):
    element = ET.SubElement(group, "HOP")
    xml_text(element, "VERSION", 1)
    xml_text(element, "NAME", row_value(item, "Name"))
    xml_text(element, "ALPHA", row_value(item, "Alpha") or row_value(catalog_hop, "Alpha"))
    amount = row_value(item, "erg_Menge")
    if present(amount):
        xml_text(element, "AMOUNT", float(amount) / 1000)
    xml_text(element, "USE", use)
    xml_text(element, "TIME", time)
    if catalog_hop is not None:
        hop_type = {1: "Aroma", 2: "Bittering"}.get(row_value(catalog_hop, "Typ"), "Both")
        form = "Pellet" if row_value(catalog_hop, "Pellets") else "Leaf"
    else:
        percentage = row_value(item, "Prozent", 0)
        hop_type = "Bittering" if percentage > 50 else "Aroma" if percentage > 0 else "Both"
        form = "Pellet"
    xml_text(element, "TYPE", hop_type)
    xml_text(element, "FORM", form)


def add_ingredients(recipe, sud, children, hop_catalog):
    hops = children.get("Hopfengaben", [])
    adjuncts = children.get("Weitere Zutaten", [])
    hop_adjuncts = [item for item in adjuncts if row_value(item, "Typ") == 100]
    if hops or hop_adjuncts:
        group = ET.SubElement(recipe, "HOPS")
        for item in hops:
            add_hop(group, item, "First Wort" if row_value(item, "Vorderwuerze") == 1 else "Boil", max(0, row_value(item, "Zeit", 0)))
        for item in hop_adjuncts:
            catalog_hop = hop_catalog.get(row_value(item, "Name"))
            add_hop(group, item, "Dry Hop", row_value(item, "Zugabedauer", 0), catalog_hop)

    fermentables = children.get("Malzschüttung", [])
    fermentable_adjuncts = [
        item for item in adjuncts
        if row_value(item, "Typ") == 4 and row_value(item, "Ausbeute", 0) > 0
    ]
    if fermentables or fermentable_adjuncts:
        group = ET.SubElement(recipe, "FERMENTABLES")
        for item in fermentables:
            element = ET.SubElement(group, "FERMENTABLE")
            xml_text(element, "VERSION", 1)
            xml_text(element, "NAME", row_value(item, "Name"))
            xml_text(element, "TYPE", "Grain")
            xml_text(element, "AMOUNT", row_value(item, "erg_Menge"))
            xml_text(element, "YIELD", row_value(item, "Potential") or 77)
            color = row_value(item, "Farbe")
            if present(color):
                xml_text(element, "COLOR", float(color) / 1.94)
        for item in fermentable_adjuncts:
            element = ET.SubElement(group, "FERMENTABLE")
            xml_text(element, "VERSION", 1)
            xml_text(element, "NAME", row_value(item, "Name"))
            xml_text(element, "TYPE", "Adjunct")
            amount = row_value(item, "erg_Menge")
            if present(amount):
                xml_text(element, "AMOUNT", float(amount) / 1000)
            xml_text(element, "YIELD", row_value(item, "Ausbeute"))
            color = row_value(item, "Farbe")
            if present(color):
                xml_text(element, "COLOR", float(color) / 1.94)

    yeasts = children.get("Hefegaben", [])
    if yeasts:
        group = ET.SubElement(recipe, "YEASTS")
        for item in yeasts:
            element = ET.SubElement(group, "YEAST")
            xml_text(element, "VERSION", 1)
            xml_text(element, "NAME", row_value(item, "Name"))
            xml_text(element, "TYPE", "Lager")
            xml_text(element, "FORM", "Dry")
            xml_text(element, "AMOUNT", 0)

    misc_adjuncts = [
        item for item in adjuncts
        if row_value(item, "Typ") == 4 and row_value(item, "Ausbeute", 0) <= 0
    ]
    if misc_adjuncts:
        group = ET.SubElement(recipe, "MISCS")
        for item in misc_adjuncts:
            element = ET.SubElement(group, "MISC")
            xml_text(element, "VERSION", 1)
            xml_text(element, "NAME", row_value(item, "Name"))
            xml_text(element, "TYPE", "Other")
            xml_text(element, "USE", "Mash" if row_value(item, "Zeitpunkt") == 2 else "Boil")
            xml_text(element, "TIME", row_value(item, "Zugabedauer", 0))
            amount = row_value(item, "erg_Menge")
            if present(amount):
                xml_text(element, "AMOUNT", float(amount) / 1000)
            xml_text(element, "AMOUNT_IS_WEIGHT", "TRUE")


def add_water(recipe, sud):
    if not present(row_value(sud, "Wasserprofil")):
        return
    group = ET.SubElement(recipe, "WATERS")
    water = ET.SubElement(group, "WATER")
    xml_text(water, "VERSION", 1)
    xml_text(water, "NAME", row_value(sud, "Wasserprofil"))
    xml_text(water, "AMOUNT", row_value(sud, "erg_W_Gesamt"))
    for mineral in ("CALCIUM", "BICARBONATE", "SULFATE", "CHLORIDE", "SODIUM", "MAGNESIUM"):
        xml_text(water, mineral, 0)


def add_mash(recipe, sud, children):
    mash_steps = children.get("Maischplan", [])
    if not mash_steps:
        return
    mash = ET.SubElement(recipe, "MASH")
    xml_text(mash, "VERSION", 1)
    xml_text(mash, "NAME", "Temperatur")
    xml_text(mash, "GRAIN_TEMP", row_value(mash_steps[0], "TempMalz"))
    steps = ET.SubElement(mash, "MASH_STEPS")
    for item in mash_steps:
        element = ET.SubElement(steps, "MASH_STEP")
        xml_text(element, "VERSION", 1)
        xml_text(element, "NAME", row_value(item, "Name"))
        infusion = row_value(item, "Typ") == 0
        xml_text(element, "TYPE", "Infusion" if infusion else "Temperature")
        xml_text(element, "STEP_TEMP", row_value(item, "TempRast"))
        xml_text(element, "STEP_TIME", row_value(item, "DauerRast"))
        if infusion:
            amount = row_value(sud, "erg_WHauptguss")
            if present(amount):
                xml_text(element, "INFUSE_AMOUNT", amount)


def add_style(recipe, sud):
    style = ET.SubElement(recipe, "STYLE")
    category = row_value(sud, "Kategorie") or "Unknown"
    xml_text(style, "VERSION", 1)
    xml_text(style, "NAME", category)
    xml_text(style, "CATEGORY", category)
    xml_text(style, "CATEGORY_NUMBER", 0)
    xml_text(style, "STYLE_LETTER", "")
    xml_text(style, "STYLE_GUIDE", "")
    xml_text(style, "TYPE", "")
    for tag in ("IBU_MIN", "IBU_MAX"):
        xml_text(style, tag, row_value(sud, "IBU"))
    color = row_value(sud, "erg_Farbe")
    if present(color):
        for tag in ("COLOR_MIN", "COLOR_MAX"):
            xml_text(style, tag, float(color) / 1.94)
    for tag in ("CARB_MIN", "CARB_MAX"):
        xml_text(style, tag, row_value(sud, "CO2"))


def render_beerxml(sud, children, hop_catalog):
    root = ET.Element("RECIPES")
    recipe = ET.SubElement(root, "RECIPE")
    xml_text(recipe, "VERSION", 1)
    xml_text(recipe, "NAME", row_value(sud, "Sudname") or f"Sud {row_value(sud, 'Sudnummer')}")
    xml_text(recipe, "TYPE", "All Grain")
    xml_text(recipe, "BREWER", "kleiner-brauhelfer-2")
    xml_text(recipe, "BATCH_SIZE", row_value(sud, "Menge"))
    xml_text(recipe, "BOIL_SIZE", row_value(sud, "WuerzemengeKochbeginn") or row_value(sud, "WuerzemengeVorHopfenseihen"))
    xml_text(recipe, "BOIL_TIME", row_value(sud, "Kochdauer"))
    xml_text(recipe, "EFFICIENCY", row_value(sud, "Sudhausausbeute") or row_value(sud, "erg_Sudhausausbeute"))
    add_style(recipe, sud)
    add_ingredients(recipe, sud, children, hop_catalog)
    add_water(recipe, sud)
    add_mash(recipe, sud, children)
    ET.indent(root, space="  ")
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def main():
    parser = argparse.ArgumentParser(
        description="Export recipes to Markdown, detail pages, and BeerXML from a Kleiner Brauhelfer 2 SQLite database."
    )
    parser.add_argument("database", help="Path to the SQLite database file")
    parser.add_argument("--table", default="Sud", help="Table name (default: Sud)")
    parser.add_argument("--columns", default=DEFAULT_COLUMNS, help=f"Comma-separated column names (default: {DEFAULT_COLUMNS})")
    parser.add_argument("--order-by", default="Sudnummer", help="Column to order by descending (default: Sudnummer)")
    parser.add_argument("--output-dir", default="content", help="Output directory for the overview and sude/ artifacts")
    parser.add_argument("--output-file", default="sude.md", help="Relative overview Markdown filename (default: sude.md)")
    args = parser.parse_args()

    columns = [column.strip() for column in args.columns.split(",") if column.strip()]
    if not columns:
        parser.error("--columns must contain at least one column")
    root = Path(args.output_dir).resolve()
    root.mkdir(parents=True, exist_ok=True)
    try:
        overview_path = inside(root, root / args.output_file)
        with sqlite3.connect(args.database) as connection:
            connection.row_factory = sqlite3.Row
            recipes, _ = load_selected_brews(connection, args.table, columns, args.order_by)
            table_is_sud = args.table == "Sud"
            atomic_write(overview_path, render_overview(columns, recipes, table_is_sud).encode("utf-8"))
            if table_is_sud:
                details_dir = inside(root, root / "sude")
                details_dir.mkdir(exist_ok=True)
                for legacy_path in details_dir.glob("sud-*"):
                    if legacy_path.is_file() and legacy_path.suffix in {".md", ".xml"}:
                        legacy_path.unlink()
                hop_catalog = load_hop_catalog(connection)
                for selected in recipes:
                    sud = connection.execute("SELECT * FROM \"Sud\" WHERE \"ID\" = ?", (selected["ID"],)).fetchone()
                    if sud is None:
                        continue
                    basename = safe_basename(sud["ID"], sud["Sudnummer"])
                    children = load_children(connection, sud["ID"])
                    detail_bundle_dir = inside(root, details_dir / basename)
                    detail_bundle_dir.mkdir(exist_ok=True)
                    atomic_write(inside(root, detail_bundle_dir / "index.md"), render_detail(sud, children, basename).encode("utf-8"))
                    atomic_write(inside(root, detail_bundle_dir / f"{basename}.xml"), render_beerxml(sud, children, hop_catalog))
    except (OSError, sqlite3.Error, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
