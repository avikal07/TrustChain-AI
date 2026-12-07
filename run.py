"""Start TrustChain AI and open the dashboard: python run.py"""
import threading, time, webbrowser
import uvicorn

PORT = 8000

if __name__ == "__main__":
    threading.Thread(target=lambda: (time.sleep(2), webbrowser.open(f"http://localhost:{PORT}")), daemon=True).start()
    uvicorn.run("app.main:app", host="127.0.0.1", port=PORT, log_level="warning")
