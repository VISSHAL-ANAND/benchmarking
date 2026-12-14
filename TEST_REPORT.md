# EMBER v0.2.0 — verification

## Publication checks

- Original backend tests rerun with the installed pinned FastAPI, Uvicorn and psutil versions: 22 passed.
- JavaScript syntax validation: passed.
- Updated Bash launcher syntax validation: passed.
- Fresh virtual environment creation: passed. Installing dependencies from the available package index failed because it returned no matching FastAPI distribution. A clean internet-connected install has not been verified.
- Original frontend and backend are preserved byte-for-byte. No synthetic benchmark results are included.

## Prior development checks

The previous Chromium smoke check exercised all eight navigation pages, real hardware API responses, settings and stale telemetry clearing. Actual loopback browser navigation was blocked in the development environment; the frontend was loaded in-process and requests were bridged to FastAPI TestClient. This is not a real browser/server end-to-end test.

Registry and GPU conditions are mocked in safety tests. Real NVIDIA execution, live Hugging Face discovery, runtime safety, model downloads, benchmark scoring, automatic result publishing and full restart recovery remain unverified or unimplemented. No benchmark execution endpoint is enabled.

The launcher binds the application to 127.0.0.1 only. Top-level requirements are pinned, but transitive dependency hashes are not locked.
