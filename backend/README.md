# Atrium backend

Python service that hosts Atrium's agents (Google ADK), the local knowledge base and the
daily report scheduler, exposed through a FastAPI HTTP API.

See the [project README](../README.md) for setup and the
[architecture notes](../docs/architecture.md) for how the pieces fit together.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
atrium            # starts the API on http://127.0.0.1:8765
pytest            # runs the test suite (no API key needed)
```
