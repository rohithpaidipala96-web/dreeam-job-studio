#!/bin/bash

# Kill any existing processes
pkill -f "python run_server.py"
pkill -f "next"
lsof -ti :3000 | xargs kill -9 2>/dev/null || true
lsof -ti :8000 | xargs kill -9 2>/dev/null || true
lsof -ti :8080 | xargs kill -9 2>/dev/null || true

# Start backend server
cd "$(dirname "$0")"
./.venv/bin/python run_server.py & 

# Start frontend
cd web
npm run dev &

# Wait a moment for servers to start
sleep 3

# Open the app in default browser
if [[ "$OSTYPE" == "darwin"* ]]; then
    open http://localhost:3000
elif [[ "$OSTYPE" == "linux-gnu"* ]]; then
    xdg-open http://localhost:3000
elif [[ "$OSTYPE" == "msys" ]]; then
    start http://localhost:3000
fi

# Keep script running
echo "✨ Dream Job Studio is running!"
echo "📱 Open http://localhost:3000 in your browser"
echo "Press Ctrl+C to stop all servers"
wait