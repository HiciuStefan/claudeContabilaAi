"""Start the ContabilaAi local server."""
import os
import sys

# Allow running as `python run.py` without installing the package
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "src"))

from contabila_ai.server.http import app

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    print(f"ContabilaAi running at http://localhost:{port}")
    app.run(debug=True, port=port)
