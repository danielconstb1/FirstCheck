"""Spare parts of every machine, in a database of its own: data/barros_parts.sqlite3. The machine database is not touched.

Build:  python parts_db.py [root folder]
Everything comes from the parts list (Stycklista) in the electrical drawing. Only the group (sensors, valves ...) is added here,
from the name in the drawing. The portal drawings (GSA) have no parts list.
"""
import os, re, sqlite3, sys, unicodedata
from contextlib import closing
from pathlib import Path
import machine_db

DB_PATH = machine_db.DB_PATH.with_name('barros_parts.sqlite3')
FIELDS = ('machine', 'tag', 'place', 'grp', 'name', 'text', 'type', 'supplier', 'article', 'qty', 'sheet', 'pdf_page', 'list_page')

# first match wins; names are compared without accents, with AE/OE/AA written as A/O/A
GROUPS = [
    ('Power supplies', r'NATAGGREGAT|POWER SUPPLY|^MODUL$'),
    ('Cabinet, mounting and labels', r'KABELSKO|KABELKANAL|KABELGENOMFORING|GALLERKANAL|FORSKRUVNING|INSATSTATNING|VINKELFLANS|BLINDSTOPP|ISOLERSLANG|MARKSKYLT|MARKNINGSATS|SKYLT|NAME ?PLATE|NOTEPLATE|PLATE 10|SKRUV$|^SKIVA$|KUGGSKIVA|ELSK[A]*PS?|E-BOX|PELARE|KONTAKT MED KAPA|LADDA PROFIL|^MONTERING|FASTSATTNING|MONTAGE|^OPERATORSPANEL|MANOVERPANEL|KONTAKTSKENA|LAMELL|^BUSSNING$|^DORR$|DORRSPARR|JORDLIST|FRIKTION|FICKA|CHASSIS|LOPRULLE|HANDTAG|KAPINSATS|^STAG$|KOMBIVINKEL|BLINDPLATTA|EMC|DRAGAVLASTNING|SYSTEMFONSTER|SIDOVAGG|CONSOLE|STYRUTRUSTNING'),
    ('Cooling and lighting', r'VARMEVAXLARE|KONDENSAT|FLAKT|MASKINLAMPA|UNIVERSALLAMPA'),
    ('Cables and connectors', r'KABEL|CABLE|FIBEROPTIK|KAPLOCK|FJADERLIST|CONNECTOR|RUND KONTAKT|^KONTAKT$|KONTAKTINSATS|KONTAKTDONSHUS|KAPUNDERDEL|KAPOVERDEL|STIFTINSATS|BUSSNINGSINSATS|LEDNINGSDOSA|YTMONTERING|KONTAKTFORBIND|BUS ANSLUT|KONTAKTDEL|^PLUG$|KOPPLINGSPLINT|ADAPTER|UTTAG|AVSLUTNINGSMOTSTAND|SNITTSTALLE|FORDELARBOX'),
    ('Terminals', r'DUBBELKONTAKT|SERIEKONTAKT|SKILJEKONTAKT|AVSLUTNINGSPLATTA|ANDKLAMMER|TVARBR|BYGEL'),
    ('Valves', r'VENTIL|LASNINGBLOCK'),
    ('Sensors and position switches', r'GRANSLAGESBRYTARE|^TRYCKBRYTARE|TEMPERATURBRYTARE|NIVABRYTARE|NIVAVAKT|FOTTORBRYTARE|FORORENINGS|LANGDMATSYSTEM|VINKELGIVARE|POSITIONSBRYTARE|SAKERHETSBRYTARE|DORRBRYTARE|AVKANNING|SKRIV/LAS|REMOTE SENSOR|VAXLA FORSTARKARE|MATSOND|MATUTRUSTNING|MASCKIN INTERFACE|VERKTYGSIDENT|MANOVERDON|^LASNING$'),
    ('Motors and drives', r'SERVO(?! CARD)|SPINDEL|MOTOR|STATOR|^ROTOR|PUMP|AMPLIFIER|REACTOR|3-FAS-FILTER|DYNAMIC BRAKE|^BROMS$|KEDJAN|BATTERI|SEPARATE DETECTOR|SHORT BAR'),
    ('CNC, panels and I/O modules', r'INPUT|OUTPUT|TERMINAL|NETWORK INTERFACE|BOARD|CPU|CARD|PMC MODULE|BASIC UNIT|INTERFACE|LANKMODUL|DISPLAY|MEMORY|I/O LINK|BLANK PANEL|DATA PANEL|OPER[A-Z]*\.? PANEL|HANDHELD|TRANSPARENT KEY'),
    ('Relays, contactors and fuses', r'HJALPSKYDD|LEDNINGSSKYDD|LEDNINGSBRYTARE|HJALPBRYTAR|VARISTOR|RELA$|^AUTOMAT$|HUVUDBRYTARE|SAFETY SWITCH|SAKRING|OPTOKOPPLARE|KONTAKTSKYDD|SAMLINGSSKENA|INMATNING|DREHANTRIEB|VRIDNING|^TACKNING|^SKYDDA|BRYTARE STORLEK|JORDFEL|ENDPLATTE|TACKLIST'),
    ('Buttons and lamps', r'TRYCKKNAPP|KOPPLINGSELEMENT|SIGNAL LAMPA|LJUSELEMENT|KONTAKTBLOCK|NYCKELBRYTARE|KONTAKTGIVARE|TRYCKSKIVA|TRYCK INSLAG|UNDERDEL OCH LOCK|FASTSOCKEL|VAGGFASTE|BLINDFORSLUT|KLARSIKT|TIDRAKNARE|^HUS$'),
    ('Software', r'MJUKVARA|SOFTWARE|WARRANTY'),
]
OTHER = 'Other'
# names of the GROB drawings, used only when no rule above fits
GROB_GROUPS = [
    ('Sensors and position switches', r'GIVARE|TRYCKSTALLARE|LAGESBRYTARE|POSITIONERING|STROMMATARE|LUFTSRAKNARE|VINKELMATARE|FLOTTOR|PROBSPETS|SKRIV-|LASENHET|IDENTSYSTEM|INFRAROD|FOTPEDAL|INDUKTIV KOPPLARE|ANALYS|LJUSRIDA|LJUSAVKANNARE|TRYCKVAKT|GRANSBRYTARE|STROMNINGSVAKT|LANGDMATARE|SCANNER|GIVARMODUL'),
    ('Power supplies', r'STROMFORSORJNING|BUFFERTMODUL|SPANNINGSMATNING'),
    ('Motors and drives', r'EFFEKTMODUL|BRAKE MODULE|FILTERMODUL|NATFILTER|MOTSTAND|URLADDNING|BROMS|AGGREGAT|STYRENHET|EXPANSION|FREKVENSOMRIKTARE|LIKRIKTARE'),
    ('Relays, contactors and fuses', r'KONTAKTOR|EFFEKTBRYTARE|HJALPKONTAKT|OVERVAKNINGSMODUL|AVSTORNING|OVERSPANNING|FRANSKILJARE|TEMPERATURREGULATOR|SKYDDSSTROMSTALLARE|DIODKOMBINATION|AKTIV EFFEKT'),
    ('CNC, panels and I/O modules', r'I/O KOMPONENT|ANSLUTNINGSENHET|ANSLUTNINGSMODUL|KOMMUNIKATION|GRANSSNITT|SWITCHBOX|OMVANDLARE|MATARKOMPONENT|MINNE|USB-STICK|ASI-|FORDELARE|ETHERNET-SWITCH|IMPULSUTVARDERING'),
    ('Buttons and lamps', r'LED-|BELYSNINGSELEMENT|MANOVERFALT|NODSTOPP|VRIDSTROMSTALLARE|UPPLASNING'),
    ('Cables and connectors', r'LEDNING|CYLINDERKONTAKT|ANSLUTNINGSKONTAKT|RUNDKONTAKT|ANSLUTNING$|ANSLUTNINGSKOMPONENT|ANSLUTNINGSELEMENT|ANSLUTNINGSBOX|FRONTRAM|HYLSA|HYLSINSATS|ETHERNETKONTAKT'),
    ('Terminals', r'KLAMMA|KLAMBLOCK|TVARFORBIND'),
    ('Cooling and lighting', r'ATERKYLNING|LAMPA'),
    ('Cabinet, mounting and labels', r'HALLARE|KLAMSKYDD|BARSKENA|TACKELEMENT|TACKHUV|TACKPLATTA|KAPA$|PLATTA|LOCK$|VINKEL$|ALUMINIUMROR|SKILJEVAGG|KAPSLING|KOPPARBAND|^SKENA|^RACK$|^RAM$|HALLVINKEL|GENOMFORING|SLUTTACKNING'),
    ('Software', r'PROGRAM'),
]
# English names of the Marposs and Zeiss drawings, used before the rules above
TIA_GROUPS = [
    ('Cables and connectors', r'CABLE|CORDSET|EXTENSION CORD|CONNECTOR|PLUG\b|SOCKET|HOUSING|KONTAKTHYLSA|VERBINDUNGSLEITUNG|SUPERFLEX|LEDNING|HOOD|PATCH|ADAPTER M12|CONNECTING LEAD|CORD\b|Y-JUNCTION'),
    ('Terminals', r'TERMINAL(?! STRIP MARKER)|CLAMPING YOKE|CROSS-CONNECT|END CLAMP|JUMPER|KLAMMA|RADKLAMMA'),
    ('Valves', r'VALVE|MANUAL ACTUATOR|OR ELEMENT|SOLENOID'),
    ('Sensors and position switches', r'SENSOR|SENSING|PROXIMITY|PRESSURE SWITCH|LIMIT SWITCH|LEVEL SWITCH|SAFETY SWITCH|LIGHT CURTAIN|TRANSDUCER|ENCODER|REFLECTOR|CAMERA|SCANNER|GIVARE'),
    ('Motors and drives', r'MOTOR MODULE|LINE MODULE|\bMOTOR\b|SINAMICS|CONTROL UNIT|INVERTER|REACTOR|SERVO|BRAKE|CYLINDER|GRIPPER|SLIDE|PUMP'),
    ('CNC, panels and I/O modules', r'ET ?200|CPU|BASIC UNIT|BASEUNIT|BUS ?ADAPTER|\bBA 2X|SCALANCE|COUPLER|TOUCH|COMFORT|KTP|IO-LINK|MEMORY CARD|SWITCH INDUSTRIAL|CPX|PROFINET|INTERFACE MODULE|SERVER MODULE|DI ?8X|DQ ?8X'),
    ('Power supplies', r'POWER SUPPLY|SITOP|SELECTIVITY'),
    ('Relays, contactors and fuses', r'CIRCUIT BREAKER|CONTACTOR|RELAY|FUSE|OUTPUT COUPLER|SWITCH DISCONNECTOR|AUX.* SWITCH|MICO|SURGE|RESIDUAL|EFFEKTBRYTARE|HJALPSTROMBRYTARE'),
    ('Buttons and lamps', r'PUSHBUTTON|SELECTOR|EMERGENCY STOP|MUSHROOM|SIGNAL COLUMN|INDICATOR LIGHT|LED MODULE|CONTACT MODULE|CONTACT BLOCK|ILLUMINATED|HOLDER|KEY-OPERATED'),
    ('Cooling and lighting', r'LED LAMP|COOLING|FAN\b|FILTER FAN|AIR CONDITION|HEAT EXCHANGER|THERMOSTAT'),
    ('Pneumatics and lubrication', r'FITTING|SILENCER|TUBE|TANG|FLOW REGULATOR|QUICK|REGULATOR|DISTRIBUTOR|MANIFOLD|CLOSURE PLATE|END PLATE|SUB-?BASE|BUSHING|G1/|LUBRICAT|PNEUMATIC|FILTER|TEE|BLANKING|COVER PLATE|BY-PASS|ELBOW|NIPPLE'),
    ('Cabinet, mounting and labels', r'MARKER|LABEL|MOUNTING|FIXING|BRACKET|CABINET|DOOR|RAIL|HANDLE|PLINTH|PANEL|PLATE|COVER|BLINDPLUGG|SUPPORT'),
]
# Swedish and German names of the Bayer and Lehnert drawings, used before the rules above
EPLAN_GROUPS = [
    ('Cables and connectors', r'^ANSLUTNINGS?(LEDNING|KABEL)|STYRKABEL|KABELHUS|KABELADAPTER|BASLEDNING|FORLANGNINGSKABEL|PROFIBUS.*(LEDNING|KONTAKT)|STICKKONTAKT|TILLSATSKAPA|TOMHUS|TOMT.*HUS|FRONTKONTAKT|FRONTST|STECKVERBINDUNG|ANSCHLUSSSTECKER|ANSCHLUSSLEITUNG|STECKDOSE|BUCHSE|HALTERAHMEN|EINBAURAHMEN|KLAMMOR LEVERERAS'),
    ('Sensors and position switches', r'NARHETSBRYTARE|NAHERUNGSSCHALTER|LJUSBARRIAR|LICHTSCHRANKE|MESSTASTER|SENSOR|LACKAGETEST|MATENHET|MESSVERSTARKER|MESSRECHNER|SICHERHEITSSCHALTER|CYLINDERBRYTARE|^RIEGEL TZ|PE-WANDLER'),
    ('Power supplies', r'REGLERAD, POT|PS ?307|LASTSTROMVERS|NETZTEIL|SITOP'),
    ('Relays, contactors and fuses', r'LEDNINGSSKYDDSBRYTARE|MOTORSKYDDSBRYTARE|MOTORSCHUTZSCHALTER|HJALPRELA|^RELA |TILLBYGGNADSBLOCK|^SKYDDSBRYTARE|SICHERUNGSAUTOMAT|SICHERHEITSKOMB|HILFSSCHUTZ|HILFSSCHALT|EINGANGSRELAIS|HAUPT/NOT|KONTAKTERWEITERUNG|KOPPLINGSENHET|OVERSPANNING|^HUVUD\+'),
    ('CNC, panels and I/O modules', r'INGANGSKORT|UTGANGSKORT|KORTPLATS|DIGITALMODUL|DIG\. EINGABE|DIGITALAUSGABE|POWERMODUL|DP-KOPPLER|SINUMERIC|^TCU|OP ?12|DIAGNOS REPEATER|ETHERNET SWITCH|PANEL MPP|TERMINALMODUL|ENERGIJUMPER|CPX'),
    ('Motors and drives', r'SIMODRIVE|SINAMICS|VIBRATIONSSTYR|^TYP DFT|NATFILTER|BORRIES'),
    ('Terminals', r'SERIEKLAMMOR|REIHENKLEMM|ENDKLAMMER|TRENNKLEMM|^ABSCHLUSS|KLEMMEN FUR PE|MATARKLAMMA|BRYTKLAMMA'),
    ('Buttons and lamps', r'DRUCK-?TASTER|SCHALTELEMENT|LEUCHTELEM|^LAMPA MED|KONTROLLAMPA|SIGNUM|NODSTOPPSKNAPP|KOMPLETTGERAT|^SCHNEIDER|^TRAGER FUR|KONTAKTBLOCK'),
    ('Pneumatics and lubrication', r'CENTRALSMORJNING'),
    ('Cooling and lighting', r'TERMOSTAT|TEMPERATURREGLER|LEUCHTSTOFF|LEUCHTE\b|UNIVERSALLAMPA|VARMEVAXLARE'),
    ('Cabinet, mounting and labels', r'^TS[- ]|GANGJARN|KOPPLINGSSKAP|INSPEKTIONSDORR|LASSKYDD|^VE \(|PROFILSCHIENE|PROFILSKENA|SCHILD|SOCKEL|^TULLEN|BLINDTULLEN|BLINDPLATTE|SYSTEMFENSTER|KLEMMENKASTEN|BODENBLECH|KABELEINFUHR|KOMFORT|VERSCHLUSSEINSATZ|SCHALTSCHRANK|ANSLUTNINGSBOX|POLYERSTOR'),
]
ORDER = ['Sensors and position switches', 'Valves', 'Motors and drives', 'CNC, panels and I/O modules', 'Relays, contactors and fuses', 'Power supplies', 'Buttons and lamps',
         'Cables and connectors', 'Terminals', 'Cooling and lighting', 'Pneumatics and lubrication', 'Cabinet, mounting and labels', 'Software', OTHER]

# legend 'ortkännetecken' printed in every MAG drawing (sheet 19), in English
PLACES = {'C': 'Electrical cabinet', 'M': 'Machine', 'OP': 'Operator panel',      # GROB
          'CC': 'Electrical cabinet', 'FC': 'Fluid cabinet', 'CP': 'General panel', 'MOP': 'Main panel', 'SOP': 'Station panel', 'TCP': 'Tool changer panel', 'MA': 'Machine',
          'MAC': 'Central control', 'WU': 'Machining unit', 'TU': 'Transport unit', 'TM': 'Tool magazine', 'PB': 'Test unit', 'MES': 'Measuring unit', 'PCD': 'Workpiece changer',
          'SC': 'Chip conveyor', 'CF': 'Clamping fixture'}

# checked by hand: the drawing shows these devices on its input sheets, but its parts list does not name them (PDF page 322, sheet 4020, is empty)
NOTES = {'SV39023': 'The parts list in this drawing is not complete: the clamping fixture sensors (1BE121.0 to 1BE125.7) and some other devices are missing.'}

def plain(name):
    t = ''.join(c for c in unicodedata.normalize('NFKD', name.upper()) if not unicodedata.combining(c))
    return t.replace('AE', 'A').replace('OE', 'O').replace('AA', 'A')

def group(name):
    t = plain(name)
    return next((g for g, rule in GROUPS if re.search(rule, t)), OTHER) if t else OTHER

def grob_group(name):
    t = plain(name); g = next((g for g, rule in GROB_GROUPS if re.search(rule, t)), '') if t else OTHER
    return g or group(name)

def tia_group(name):
    t = plain(name); g = grob_group(name)
    return next((k for k, rule in TIA_GROUPS if re.search(rule, t)), g) if t else OTHER

def eplan_group(name):
    t = plain(name); g = next((k for k, rule in EPLAN_GROUPS if re.search(rule, t)), '') if t else OTHER
    return g or tia_group(name)

def group_by_article(found):
    """Names in another language (one GROB drawing is in German): the group of the same article in the other machines."""
    known = {}
    for _, parts, _ in found:
        for r in parts:
            if r['article'] and r['grp'] != OTHER: known.setdefault(r['article'], {}).setdefault(r['grp'], []).append(1)
    for _, parts, _ in found:
        for r in parts:
            if r['grp'] == OTHER and len(known.get(r['article'], ())) == 1: r['grp'] = next(iter(known[r['article']]))

def place_code(tag):
    m = re.match(r'^=?\w*\+(\w+)', tag)
    return m[1] if m else ''

def place_label(code):
    """'1CF1' -> 'Clamping fixture 1 (+1CF1)': the digit in front is the station."""
    m = re.fullmatch(r'(\d*)([A-Z]+)(\d*)', code)
    name = PLACES.get(m[2]) if m else None
    if not name: return f'+{code}' if code else ''
    return f"{name}{' ' + (m[1] or m[3]) if m[1] or m[3] else ''} (+{code})"

def short_tag(tag): return re.sub(r'^=\w*(?=\+)', '', tag)

def squeeze(text): return re.sub(r'[^0-9a-z]', '', plain(text).casefold())

def collect(machine, rows, group=group):
    """One record per device and article; the quantities are added and every sheet is kept."""
    out = {}
    for r in rows:
        if not (r['name'] or r['type']) and not re.fullmatch(r'[A-Z]+\.\d+\.\d+', r['article']): continue      # remarks and empty lines of the list
        text = ', '.join(x for x in (r['text1'], r['text2']) if x); tag = short_tag(r['tag']); key = (tag, r['name'], text, r['type'], r['supplier'], r['article'])
        p = out.setdefault(key, {'machine': machine, 'tag': tag, 'place': place_code(r['tag']), 'grp': group(r['name']), 'name': r['name'], 'text': text, 'type': r['type'], 'supplier': r['supplier'],
                                 'article': r['article'], 'qty': 0, 'sheet': [], 'pdf_page': r['pdf_page'], 'list_page': r['list_page']})
        p['qty'] += int(r['qty']) if r['qty'].isdigit() else 0
        if r['sheet'] and r['sheet'] not in p['sheet']: p['sheet'].append(r['sheet'])
    return [{**p, 'sheet': ', '.join(p['sheet'])} for p in out.values()]

def _job(a):
    import parts_import, schematic_import as s
    machine, path, origin = a; grob = origin == 'Siemens'; tia = '_TIA/' in path.replace('\\', '/'); eplan = re.search(r'_(LEHNERT|BAYER|VIVERK)/', path.replace('\\', '/')); reader = s.load_pypdf().PdfReader(path)
    if tia: import tia_drawing; rows, printed = tia_drawing.read_parts(reader)
    elif eplan: import eplan_drawing; rows, printed = eplan_drawing.read_parts(reader) if eplan[1] != 'VIVERK' else ([], 0)      # Viverk: pictures without text
    elif grob: import grob_drawing; rows, printed = grob_drawing.read_parts(reader)
    else: rows, printed = parts_import.read_parts(reader)
    if len(rows) != printed: raise ValueError(f'{machine}: {len(rows)} rows read, {printed} lines printed in the parts list')
    return machine, collect(machine, rows, eplan_group if eplan else tia_group if tia else grob_group if grob else group), len(rows)

def build(root, path=DB_PATH, source=machine_db.DB_PATH):
    from concurrent.futures import ProcessPoolExecutor
    root, path = Path(root).resolve(), Path(path); tmp = path.with_suffix('.tmp'); tmp.unlink(missing_ok=True)
    with machine_db._open(source) as db: drawings = db.execute("SELECT s.machine, s.path, m.origin FROM sources s JOIN machines m USING(machine) WHERE s.kind='drawing' ORDER BY s.machine").fetchall()
    with ProcessPoolExecutor(max(1, min(8, (os.cpu_count() or 2) // 2))) as ex: found = list(ex.map(_job, [(m, str(root / p), o) for m, p, o in drawings]))
    if all(o == 'Siemens' for *_, o in drawings): group_by_article(found)
    if not any(p for _, p, _ in found): raise SystemExit('No parts list found in the drawings.')
    with closing(sqlite3.connect(tmp)) as db, db:
        db.execute(f"CREATE TABLE parts({', '.join(f + (' INTEGER' if f in ('qty', 'pdf_page', 'list_page') else ' TEXT') for f in FIELDS)})")
        db.execute('CREATE TABLE drawings(machine TEXT PRIMARY KEY, path TEXT, lines INTEGER)')
        for (m, parts, lines), (_, p) in zip(found, [d[:2] for d in drawings]):
            db.executemany(f"INSERT INTO parts VALUES({','.join('?' * len(FIELDS))})", [tuple(r[f] for f in FIELDS) for r in parts]); db.execute('INSERT INTO drawings VALUES(?,?,?)', (m, p, lines))
        db.execute('CREATE INDEX parts_i ON parts(machine)')
    os.replace(tmp, path)
    return [(m, lines, len(parts)) for m, parts, lines in found]

def load(path=DB_PATH):
    """Every part of every machine, ready to search; [] without a database."""
    if not Path(path).exists(): return []
    with machine_db._open(path) as db: rows = [dict(zip(FIELDS, r)) for r in db.execute(f"SELECT {','.join(FIELDS)} FROM parts ORDER BY rowid")]
    rank = {g: i for i, g in enumerate(ORDER)}
    for r in rows:
        words = (r['tag'], r['name'], r['text'], r['type'], r['supplier'], r['article'])
        r['find'] = ' | '.join(words).casefold(); r['code'] = '|'.join(map(squeeze, words)); r['rank'] = rank[r['grp']]
    return sorted(rows, key=lambda r: (r['machine'], r['rank']))

def drawing(machine, path=DB_PATH):
    with machine_db._open(path) as db: row = db.execute('SELECT path FROM drawings WHERE machine=?', (machine,)).fetchone()
    if row: return next((up / row[0] for up in Path(path).resolve().parents if (up / row[0]).exists()), None)

def search(rows, query='', machine='', grp='', place=''):
    """Every word must match; '1be121.0', 'BES516' and 'BES-516' all find their part."""
    words = [(w, squeeze(w)) for w in query.casefold().split()]
    return [r for r in rows if (not machine or r['machine'] == machine) and (not grp or r['grp'] == grp) and (not place or r['place'] == place)
            and all(w in r['find'] or (z and z in r['code']) for w, z in words)]

def same_part(rows, part):
    """{machine: quantity} of the same article: same type and supplier, or the same article number when there is no type."""
    key = (lambda r: (squeeze(r['type']), squeeze(r['supplier']))) if part['type'] else (lambda r: ('', r['article'], r['name']))
    out = {}
    for r in rows:
        if bool(r['type']) == bool(part['type']) and key(r) == key(part): out[r['machine']] = out.get(r['machine'], 0) + r['qty']
    return out

if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'): sys.stdout.reconfigure(encoding='utf-8')
    for m, lines, n in build(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parents[2]): print(f'{m}: {lines} lines in the parts list, {n} parts' if lines else f'{m}: no parts list in the drawing')
    print(f'Parts database ready: {DB_PATH} ({DB_PATH.stat().st_size / 1e6:.1f} MB)')