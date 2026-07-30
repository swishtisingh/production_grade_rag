# production_grade_rag
rag project for portfolio

# command to activate venv
source .venv/bin/activate 

# command to add dependencies
uv add langchain openai chromadb python-dotenv
uv add "fastapi>=0.115.0"  #to pin version
uv sync  # install everything from the lockfile
uv add --dev <package>        # add a dev dependency
uv run pytest                 # run tests without activating the venv
uv run ruff check .
uv run mypy

