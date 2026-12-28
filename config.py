"""Configuration and constants for Free Fire Character Skill Equip Tool (Premium Edition)."""

from pathlib import Path

# Paths
BASE_DIR = Path(__file__).resolve().parent
SESSION_CACHE_FILE = BASE_DIR / ".session_cache.json"

# Free Fire Endpoints
DEFAULT_SERVER_URL = "https://clientbp.ppmainecoonghj.com"
DEFAULT_RELEASE_VERSION = "OB55"

# Cryptographic Keys (Verified AES-128-CBC)
DEFAULT_AES_KEY = b"Yg&tc%DEuh6%Zc^8"
DEFAULT_AES_IV = b"6oyZDr22E3ychjM%"

# Unity WebRequest Headers
CLIENT_HEADERS = {
    "User-Agent": "UnityPlayer/2018.4.12f1 (UnityWebRequest/1.0, libcurl/8.5.0-DEV)",
    "Connection": "Keep-Alive",
    "Accept-Encoding": "deflate, gzip",
    "Content-Type": "application/x-www-form-urlencoded",
    "Expect": "100-continue",
    "X-Unity-Version": "2018.4.12f1",
    "X-GA": "v1 1",
    "Accept": "*/*",
}

# Default Target Character: HOMER (Verified ID: 102000037, Active Skill: 5506)
DEFAULT_CHARACTER = {
    "character_id": 102000037,
    "name": "Homer",
    "active_skill_id": 5506,
    "active_skill_name": "Senses Shockwave (Seeker Drone)",
    "description": "Releases a seeker drone towards the nearest enemy within 100m, dealing 25 damage, reducing 60% movement speed and 35% firing speed.",
}

# Default Recommended Passives (Verified 4/4 Unlocked on All Accounts)
DEFAULT_PASSIVES = [
    {"id": 706, "name": "Kelly (Dash Sprint)"},
    {"id": 4806, "name": "Chrono (Time Turner)"},
    {"id": 4106, "name": "D-Bee (Bullet Beats)"},
]

# Character Unlock Groups (Verified from GetNewbieGuideDesc & GiveAccountNewbieRoles)
# Group 3 contains Homer (102000037), Kelly (102000007), D-Bee (102000026), and Male Survivor (101000011)
CHARACTER_UNLOCK_GROUPS = [1, 2, 3, 4, 7, 8, 9, 10]

# Supported Characters (Verified IDs)
KNOWN_CHARACTERS = {
    102000037: {"name": "Homer", "type": "Active Character (Seeker Drone)"},
    102000007: {"name": "Kelly", "type": "Dash Runner"},
    102000010: {"name": "Maxim", "type": "Gluttony Fast Medkit"},
    102000026: {"name": "D-Bee", "type": "Bullet Beats"},
    102000018: {"name": "Alok", "type": "Drop the Beat Active"},
    102000028: {"name": "Chrono", "type": "Time Turner Shield"},
    102000041: {"name": "Tatsuya", "type": "Rebel Rush Dash"},
    102000043: {"name": "Santino", "type": "Shape Splitter Mannequin"},
    102000011: {"name": "Wukong", "type": "Camouflage Bush"},
    102000025: {"name": "K (KSHMR)", "type": "Master of All"},
    102000045: {"name": "Orion", "type": "Crimson Crush"},
    102000030: {"name": "Thiva", "type": "Vital Vibe Booster"},
    102000031: {"name": "Dimitri", "type": "Healing Heartbeat"},
    101000011: {"name": "Default Survivor (Male)", "type": "Starter"},
    101000023: {"name": "Default Survivor (Female)", "type": "Starter"},
    102000001: {"name": "Adam (Primis)", "type": "Starter"},
    102000002: {"name": "Eve (Nulla)", "type": "Starter"},
    102000003: {"name": "Andrew", "type": "Armor Specialist"},
}

# Active Skills Catalog (Verified IDs)
ACTIVE_SKILLS = {
    5506: {"name": "Homer (Senses Shockwave)", "desc": "Releases a seeker drone dealing 25 damage and 60% slow"},
    1806: {"name": "Alok (Drop the Beat)", "desc": "5m aura restoring HP and boosting movement speed"},
    4806: {"name": "Chrono (Time Turner)", "desc": "Creates force field blocking 800 damage"},
    5706: {"name": "Tatsuya (Rebel Rush)", "desc": "Dashes forward at high velocity"},
    4306: {"name": "Santino (Shape Splitter)", "desc": "Spawns 200HP mannequin and teleports back"},
    1106: {"name": "Wukong (Camouflage)", "desc": "Transforms into bush with reset on knock"},
    2506: {"name": "K (Master of All)", "desc": "EP booster and HP conversion aura"},
    4506: {"name": "Orion (Crimson Crush)", "desc": "Invulnerable energy drain wave"},
    0:    {"name": "None / Empty", "desc": "Leave active skill slot empty"},
}

# Passive Skills Catalog (Verified IDs)
PASSIVE_SKILLS = {
    706:  {"name": "Kelly (Dash Sprint)", "desc": "Increases sprinting speed by 6%"},
    4806: {"name": "Chrono (Time Turner)", "desc": "Force field defense boost"},
    4106: {"name": "D-Bee (Bullet Beats)", "desc": "Increases speed and accuracy while firing on the move"},
    506:  {"name": "Maxim (Gluttony)", "desc": "Eats medkits and mushrooms 25% faster"},
    806:  {"name": "Hayato (Bushido)", "desc": "Increases armor penetration as HP drops"},
    306:  {"name": "Andrew (Armor Specialist)", "desc": "Reduces vest durability loss"},
    1406: {"name": "Luqueta (Hat Trick)", "desc": "Increases maximum HP up to +50 per kill"},
    906:  {"name": "Moco (Hacker's Eye)", "desc": "Tags hit enemies on map for teammates"},
    1906: {"name": "Jota (Sustained Raids)", "desc": "Restores HP on bullet hits and knocks"},
    0:    {"name": "None / Empty", "desc": "Leave slot empty"},
}

APP_TITLE = "JXE PROTOCOL SUITE"
APP_VERSION = "6.0.0 (Cyber-Pro)"
