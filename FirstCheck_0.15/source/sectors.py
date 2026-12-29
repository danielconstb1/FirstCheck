"""The sectors of the plant. Each sector has its own machine database and its own spare parts database."""
from collections import namedtuple
from pathlib import Path

DATA = Path(__file__).resolve().parent / 'data'
Sector = namedtuple('Sector', 'name title db parts folder')
SECTORS = (Sector('CH2', 'MAG machines and portals (Fanuc), measuring, washers and assembly (Siemens)', DATA / 'barros_machines.sqlite3', DATA / 'barros_parts.sqlite3', ''),
           Sector('CH3', 'GROB and other machines (Siemens)', DATA / 'barros_ch3.sqlite3', DATA / 'barros_ch3_parts.sqlite3', 'CH3'))

def get(name): return next(s for s in SECTORS if s.name == name)

def available(): return [s for s in SECTORS if s.db.exists()]

def parts_for(db):
    """Spare parts database that belongs to a machine database (same folder, also in copies)."""
    db = Path(db); return db.with_name(next((s.parts.name for s in SECTORS if s.db.name == db.name), SECTORS[0].parts.name))
