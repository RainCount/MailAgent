#!/bin/bash
# Startup script for Mail Agent backend

echo "Starting FastAPI backend..."
uvicorn main:app --host 0.0.0.0 --port 5000 --reload
