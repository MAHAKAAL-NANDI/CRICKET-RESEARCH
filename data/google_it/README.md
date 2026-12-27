# GOOGLE IT data directory

This directory is intentionally separate from DATA ROOM.

Runtime files (created only by GOOGLE IT) are:
- `fixture.json`: exact target fixture identity, including verified venue ID and slug.
- `research.json`: GOOGLE IT's independent evidence and report-section state.
- `scorecard-cache.sqlite`: GOOGLE IT's own scorecard cache.

Do not copy DATA ROOM research or cache files here as a substitute for independent collection. Do not add credentials or secrets to these files. A fixture without verified venue identity must fail closed.
