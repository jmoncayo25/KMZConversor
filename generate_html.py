#!/usr/bin/env python3
"""
Genera un archivo HTML por cada placemark en el KMZ,
usando la plantilla PLANTILLA_NPTARD_HTML.txt como base.
"""
import copy
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from bs4 import BeautifulSoup

KMZ_PATH = Path("kmz/PUNTOS_NPTARD_NORTE.kmz")
TEMPLATE_PATH = Path("templates/PLANTILLA_NPTARD_HTML.txt")
OUTPUT_DIR = Path("output")

KML_NS = "http://www.opengis.net/kml/2.2"


def normalize_text(value: str) -> str:
    replacements = {
        "±": "ñ",
        "Ý": "í",
        "╔": "Á",
        "╔": "Á",
        "ß": "á",
        "Ú": "é",
    }
    normalized = value or ""
    for old, new in replacements.items():
        normalized = normalized.replace(old, new)
    return normalized.strip()


def safe_filename(name: str) -> str:
    name = re.sub(r'[<>:"/\\|?*]', '_', name)
    name = re.sub(r'\s+', '_', name.strip())
    return name[:80]


def extract_kml_placemarks(kmz_path: Path) -> list:
    with zipfile.ZipFile(kmz_path) as zf:
        kml_name = next(n for n in zf.namelist() if n.endswith('.kml'))
        kml_content = zf.read(kml_name).decode('utf-8')

    kml_content = re.sub(r'\s+xsi:[a-zA-Z]+=\s*"[^"]*"', '', kml_content)

    root = ET.fromstring(kml_content)
    placemarks = []

    for pm in root.iter(f'{{{KML_NS}}}Placemark'):
        name_el = pm.find(f'{{{KML_NS}}}name')
        name = name_el.text.strip() if name_el is not None else ''

        coords_el = pm.find(f'.//{{{KML_NS}}}coordinates')
        coords_raw = coords_el.text.strip() if coords_el is not None else ''
        if coords_raw:
            parts = coords_raw.split(',')
            lon, lat = float(parts[0]), float(parts[1])
        else:
            lon, lat = None, None

        desc_el = pm.find(f'{{{KML_NS}}}description')
        desc_html = None
        if desc_el is not None and desc_el.text and desc_el.text.strip():
            desc_html = desc_el.text.strip()

        placemarks.append({
            'name': name,
            'lat': lat,
            'lon': lon,
            'description_html': desc_html,
        })

    return placemarks


def parse_description_fields(html: str) -> dict:
    soup = BeautifulSoup(html, 'html.parser')

    fields = {}

    title = soup.find('title')
    fields['title'] = title.get_text(strip=True) if title else ''

    badge = soup.find(class_='badge')
    fields['badge'] = badge.get_text(strip=True) if badge else ''

    station = soup.find(class_='station-name')
    fields['station_name_inner'] = station.decode_contents() if station else ''

    stat_values = soup.find_all(class_='stat-value')
    fields['year'] = stat_values[0].get_text(strip=True) if len(stat_values) > 0 else ''
    fields['campaign'] = stat_values[1].get_text(strip=True) if len(stat_values) > 1 else ''

    td_values = soup.find_all(class_='td-value')

    def td_inner(idx):
        if idx < len(td_values):
            return td_values[idx].decode_contents().strip()
        return ''

    fields['tipo_vertimiento'] = td_inner(0)
    fields['tipo_actividad'] = td_inner(1)
    fields['territorial'] = td_inner(2)
    fields['caudal'] = td_inner(3)
    fields['carga_dbo5'] = td_inner(4)
    fields['carga_sst'] = td_inner(5)

    chip = soup.find(class_='coord-chip')
    fields['map_url'] = chip.get('href', '') if chip else ''
    fields['coord_text'] = chip.get_text(strip=True) if chip else ''

    muni = soup.find(class_='muni-text')
    if muni:
        strong = muni.find('strong')
        fields['municipio'] = strong.get_text(strip=True) if strong else ''
        muni_text = muni.get_text(separator='\n')
        parts = [p.strip() for p in muni_text.split('\n') if p.strip()]
        fields['departamento'] = parts[1] if len(parts) > 1 else ''
    else:
        fields['municipio'] = ''
        fields['departamento'] = ''

    return fields


def parse_table_description_fields(html: str, default_name: str, lat, lon) -> dict:
    soup = BeautifulSoup(html, 'html.parser')
    rows = {}

    for tr in soup.find_all('tr'):
        cells = tr.find_all('td')
        if len(cells) != 2:
            continue
        key = normalize_text(cells[0].get_text(' ', strip=True))
        value = normalize_text(cells[1].get_text(' ', strip=True))
        if key:
            rows[key] = value

    station_name = rows.get('Usuario') or default_name
    map_url = '#'
    coord_text = '📍 —'
    if lat is not None and lon is not None:
        map_url = f'https://www.google.com/maps?q={lat:.6f},{lon:.6f}'
        coord_text = f'📍 {lat:.4f}, {lon:.4f}'

    return {
        'title': station_name,
        'badge': 'Usuario',
        'station_name_inner': station_name,
        'year': rows.get('Año', ''),
        'campaign': f"Camp. {rows['Campaña']}" if rows.get('Campaña') else '',
        'tipo_vertimiento': rows.get('Tipo_de_ve', ''),
        'tipo_actividad': rows.get('Tipo_Activ', ''),
        'territorial': rows.get('Territoria', ''),
        'caudal': rows.get('Caudal__L_', ''),
        'carga_dbo5': rows.get('Carga_cont', ''),
        'carga_sst': rows.get('Carga_co_1', ''),
        'map_url': map_url,
        'coord_text': coord_text,
        'municipio': rows.get('Municipio', ''),
        'departamento': '',
    }


def build_fields_from_coords(name: str, lat, lon) -> dict:
    coord_text = f'📍 {lat:.4f}, {lon:.4f}' if lat is not None else '📍 —'
    map_url = f'https://www.google.com/maps?q={lat:.6f},{lon:.6f}' if lat is not None else '#'
    return {
        'title': name,
        'badge': 'Usuario',
        'station_name_inner': name,
        'year': '',
        'campaign': '',
        'tipo_vertimiento': '',
        'tipo_actividad': '',
        'territorial': '',
        'caudal': '',
        'carga_dbo5': '',
        'carga_sst': '',
        'map_url': map_url,
        'coord_text': coord_text,
        'municipio': '',
        'departamento': '',
    }


def set_inner_html(tag, html_str: str) -> None:
    """Replace a tag's contents with the given HTML string."""
    tag.clear()
    parsed = BeautifulSoup(html_str, 'html.parser')
    for child in list(parsed.children):
        tag.append(copy.copy(child))


def render_template(template_soup: BeautifulSoup, fields: dict) -> str:
    soup = copy.deepcopy(template_soup)

    title = soup.find('title')
    if title:
        title.string = fields['title']

    badge = soup.find(class_='badge')
    if badge:
        badge.string = fields['badge']

    station = soup.find(class_='station-name')
    if station:
        set_inner_html(station, fields['station_name_inner'])

    stat_values = soup.find_all(class_='stat-value')
    if len(stat_values) > 0:
        stat_values[0].string = fields['year']
    if len(stat_values) > 1:
        stat_values[1].string = fields['campaign']

    td_values = soup.find_all(class_='td-value')
    pairs = [
        ('tipo_vertimiento', 0),
        ('tipo_actividad', 1),
        ('territorial', 2),
        ('caudal', 3),
        ('carga_dbo5', 4),
        ('carga_sst', 5),
    ]
    for key, idx in pairs:
        if idx < len(td_values):
            set_inner_html(td_values[idx], fields[key])

    chip = soup.find(class_='coord-chip')
    if chip:
        chip['href'] = fields['map_url']
        set_inner_html(chip, fields['coord_text'])

    muni = soup.find(class_='muni-text')
    if muni:
        inner = f'<strong>{fields["municipio"]}</strong><br>{fields["departamento"]}'
        set_inner_html(muni, inner)

    return str(soup)


def main():
    OUTPUT_DIR.mkdir(exist_ok=True)

    template_html = TEMPLATE_PATH.read_text(encoding='utf-8')
    template_soup = BeautifulSoup(template_html, 'html.parser')

    placemarks = extract_kml_placemarks(KMZ_PATH)
    print(f'Found {len(placemarks)} placemarks.\n')

    for pm in placemarks:
        name = pm['name']
        print(f'Processing: {name}')

        if pm['description_html']:
            fields = parse_description_fields(pm['description_html'])
            if not any(fields.get(key) for key in ('station_name_inner', 'year', 'campaign', 'tipo_vertimiento', 'tipo_actividad', 'territorial', 'caudal', 'carga_dbo5', 'carga_sst', 'municipio')):
                fields = parse_table_description_fields(pm['description_html'], name, pm['lat'], pm['lon'])
            if not fields.get('map_url') and pm['lat'] is not None:
                fields['map_url'] = f'https://www.google.com/maps?q={pm["lat"]:.6f},{pm["lon"]:.6f}'
            if not fields.get('coord_text') and pm['lat'] is not None:
                fields['coord_text'] = f'📍 {pm["lat"]:.4f}, {pm["lon"]:.4f}'
            if not fields.get('title'):
                fields['title'] = name
            if not fields.get('station_name_inner'):
                fields['station_name_inner'] = name
            if fields.get('municipio') and not fields.get('departamento'):
                fields['departamento'] = 'Antioquia'
        else:
            fields = build_fields_from_coords(name, pm['lat'], pm['lon'])

        html_output = render_template(template_soup, fields)

        out_file = OUTPUT_DIR / f'{safe_filename(name)}.html'
        out_file.write_text(html_output, encoding='utf-8')
        print(f'  → Saved: {out_file}')

    print(f'\nDone! {len(placemarks)} HTML files generated in "{OUTPUT_DIR}/"')


if __name__ == '__main__':
    main()
