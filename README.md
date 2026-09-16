# EntityNexus — Autonomous Corporate AML Due Diligence & SRA Intake Engine

[![Tests](https://img.shields.io/badge/Tests-41%20Passed-emerald.svg)](tests/)
[![Python](https://img.shields.io/badge/Python-3.12%20%7C%203.14-blue.svg)](requirements.txt)
[![SRA Compliant](https://img.shields.io/badge/SRA%20Rules-6.1%20%7C%206.2%20%7C%206.3-amber.svg)](backend/services/conflict_engine.py)
[![MLR 2017](https://img.shields.io/badge/UK%20MLR%202017-Reg%2028%20%7C%20Reg%2033%20%7C%20Reg%2037-indigo.svg)](backend/services/cmra_generator.py)
[![License](https://img.shields.io/badge/License-MIT-slate.svg)](LICENSE)

**EntityNexus** is an institutional financial crime risk intelligence and onboarding platform engineered for UK law firms, private banks, and regulated financial institutions. It automates multi-tier ultimate beneficial ownership (UBO) unwrapping, SRA legal conflict detection, OFSI 50% aggregate sanctions calculations, and SRA Statutory Client & Matter Risk Assessment (CMRA) generation.

---

## Key Enterprise Modules

### 1. Multi-Tier Recursive UBO Unwrapping
- Recursively traces intermediate holding companies and dilution paths across complex corporate networks.
- Accurately computes statutory natural-person UBOs against the **≥25% threshold** under UK MLR 2017 and JMLSG guidelines.
- Detects circular reciprocal shareholding loops to prevent infinite recursion.

### 2. UK MLR 2017 Reg 37 Listed PLC & Regulated Institution Exemption
- Distinguishes publicly traded entities (e.g. FTSE 100 / commercial banks like Lloyds Bank PLC and Barclays PLC) from private shell vehicles.
- Does not penalize publicly traded entities for 0 statutory natural-person UBOs.
- Grants **Simplified Due Diligence (SDD)** status under Regulation 37 and records Senior Managing Officials (SMO) under Regulation 5(1)(b).

### 3. SRA Legal Conflict & Matter Intake Engine
- Evaluates extracted corporate entities and natural persons against active firm matters pursuant to the **SRA Code of Conduct**:
  - **SRA Rule 6.2 (Direct Adverse Conflict)**: Blocks retainers where network nodes match opposing litigation defendants.
  - **SRA Rule 6.3 (Information Barriers / Ethical Walls)**: Mandates ethical walls where entities match existing active clients.

### 4. OFSI 50% Aggregate Sanctions & Control Engine
- Automatically aggregates indirect and direct minority stakes held by multiple designated persons under the **Sanctions and Anti-Money Laundering Act 2018 (SAMLA 2018)**.
- Triggers statutory **Asset Freeze** mandates if aggregated sanctioned ownership meets or exceeds 50%, or if de facto board dominance is detected.

### 5. ECCTA 2023 Verification Checker
- Enforces compliance under the **Economic Crime and Corporate Transparency Act 2023**:
  - **Section 51 Restrictions**: Flags corporate directorships lacking natural-person ACSP registration.
  - **Address Integrity**: Flags mass-formation virtual address hubs and PO Boxes lacking commercial presence.

### 6. Statutory CMRA File Note Generator
- Implements official **SRA Client and Matter Risk Assessment (CMRA)** generation under UK MLR 2017 Regulations 28 & 33.
- Factors in practice area sectoral risk (Commercial Real Estate, M&A, Trusts), deal consideration thresholds (> £1,000,000), and cash/bearer funding to mandate Enhanced Due Diligence (EDD) where statutory triggers occur.
- Outputs print-ready SRA sign-off declaration file notes.

### 7. Global GLEIF Level 2 & FATF Secrecy Engine
- Integrates with the **Global Legal Entity Identifier Foundation (GLEIF)** API to pull Level 2 Direct Accounting Parents and Ultimate Consolidating Parents.
- Applies automated +20 risk score adjustments and statutory flags on high-risk secrecy jurisdictions (BVI, Cayman Islands, Panama, Cyprus, Seychelles, Delaware LLCs).

### 8. RFC-8785 Cryptographic Audit Vault
- Deterministically serializes and hashes analysis snapshots using canonical JSON formatting (RFC-8785) and SHA-256 digests.
- Provides tamper-evident proof of CDD/EDD decisions for SRA and FCA compliance inspections.

---

## Tech Stack
- **Backend**: FastAPI, NetworkX, HTTPX, Pydantic, Python-dotenv, SQLite.
- **Frontend**: TailwindCSS, D3.js (Force-Directed Graph with zoom & node centering), Marked.js.
- **Testing**: Pytest, AnyIO, Starlette TestClient (41 automated tests).
- **Deployment**: Docker, Docker Compose, Vercel Serverless.

---

## Getting Started

### 1. Clone & Setup
```bash
git clone https://github.com/gogulashashank/Compliance-Pulse-.git
cd Compliance-Pulse-

python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Configure Environment
Create a `.env` file in the root directory:
```bash
COMPANIES_HOUSE_API_KEY="your_api_key_here"  # Optional: verified cached fallbacks included
OPENSANCTIONS_API_KEY=""                     # Optional
```

### 3. Run the Development Server
```bash
uvicorn app:app --host 127.0.0.1 --port 8000 --reload
```
Visit `http://127.0.0.1:8000` to access the interactive platform.

### 4. Run Automated Test Suite
```bash
pytest tests/ -v
```

---

## License
MIT License. Developed for enterprise risk intelligence & compliance automation.
