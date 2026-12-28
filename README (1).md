# JXE Homer Character Skill Equip Tool 

A high-performance terminal tool for unlocking and equipping **HOMER (ID: 102000037)** with **all 4/4 skills** directly to Free Fire Preset 1 and Preset 50 via authoritative Protobuf wire encoding and pure JWT authentication.

---

##  Key Features
- **Pure JWT Token Auth**: Fast, direct Bearer token authentication with persistent local session caching.
- **Automated Character & Role Unlocking**: Unlocks Homer (`102000037`), Kelly (`102000007`), D-Bee (`102000026`), and guide role presets via `GetNewbieGuideDesc` and `GiveAccountNewbieRoles`.
- **Authoritative 4/4 Skills Applied**:
  - **Slot 0 (Active)**: Homer — Senses Shockwave Drone (`5506`)
  - **Slot 1 (Passive)**: Kelly — Dash Sprint (`706`)
  - **Slot 2 (Passive)**: Chrono — Time Turner Shield (`4806`)
  - **Slot 3 (Passive)**: D-Bee — Bullet Beats Accuracy & Speed (`4106`)
- **Authoritative Field 1 Hero Switch**: Sends root Field 1 character switch in `SelectPresetLoadout` so the equipped hero swaps immediately on live servers.
- **Dual-Preset Synchronization**: Synchronizes both `PRESET 1` (Lobby Vault) and `PRESET 50` (In-Match BR Slot).
- **Streamlined Cyber-Pro Interface**: Clean box formatting, real-time step progress animation, and concise developer menu.
- **Authoritative Verification**: Queries `GetPlayerPersonalShow` with wire Protobuf decoding to confirm all 4 slots active.

---

##  Quick Start

### 1. Install Dependencies
```bash
pip install -r requirements.txt
```

### 2. Launch Interactive Tool
```bash
python main.py
```

### 3. Non-Interactive CLI Usage
```bash
# Auto-unlock characters & equip HOMER to Presets:
python main.py --token <YOUR_JWT_TOKEN> --auto

# Unlock all character & guide role presets only:
python main.py --token <YOUR_JWT_TOKEN> --unlock-all
```

---

##  Files
- `main.py`: Premium Terminal CLI Tool
- `config.py`: Verified endpoints, keys, Homer defaults (`102000037`), and skill database (`5506`)
- `requirements.txt`: Lightweight dependencies (`httpx`, `pycryptodome`)
- `README.md`: Documentation
