#!/bin/zsh
set -e
cd "${0:A:h}"
if [[ ! -x .venv/bin/python ]]; then
    uv sync --locked
fi
exec .venv/bin/python -m streamlit run app.py --server.address 127.0.0.1 --server.headless false --browser.serverAddress 127.0.0.1
