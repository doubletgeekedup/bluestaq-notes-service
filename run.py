"""Entry point. All application code lives in the app package;
this file only creates the app and runs it.

    python run.py          # serves on http://localhost:5000
"""
from app import create_app

app = create_app()

if __name__ == "__main__":
    # 0.0.0.0 so the service is reachable from outside a container;
    # locally it is still just http://localhost:5000.
    app.run(host="0.0.0.0", port=5000)
