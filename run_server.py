#!/usr/bin/env python3
"""Run the FastAPI app with a guarded sys.path so the `api` package is discoverable.

Usage:
  ./web/.venv/bin/python run_server.py
"""
import sys
import os

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import importlib
import uvicorn

def main():
    m = importlib.import_module('api.main')
    app = getattr(m, 'app')
    port = int(os.environ.get('PORT', 8080))
    uvicorn.run(app, host='127.0.0.1', port=port, log_level='info')

if __name__ == '__main__':
    main()
