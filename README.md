# india-aqi-nilus

Nilus custom-source connectors for one project: India's real-time Air Quality Index (CPCB data published on data.gov.in,
listed on API Setu) loaded into the DataOS Lakehouse, a Vulcan data product on top, and a website that queries it.

Nilus clones this repository (git-sync) before every run and imports the classes in `connectors/`
(`spec.repo.url: https://github.com/Akshayram11/india-aqi-nilus`, `baseDir: connectors`).

Rules:
- This repository is public. Never commit a key, token, password or `.env`. The data.gov.in API key lives in a DataOS Secret
  and reaches the pipeline as an environment variable.
- Only top-level `*.py` files in `connectors/` are scanned; extra packages go in `connectors/requirements.txt`.
