"""Copy this file into a Kaggle notebook (or %run it) to serve the playground API.

Does not contain secrets. Read NGROK_AUTH_TOKEN from Kaggle Secrets.
"""
from __future__ import annotations

import os
import sys
import threading
import time


def main() -> None:
    from kaggle_secrets import UserSecretsClient
    from pyngrok import ngrok
    import uvicorn

    token = UserSecretsClient().get_secret("NGROK_AUTH_TOKEN")
    if not token:
        raise RuntimeError(
            "Kaggle Secret NGROK_AUTH_TOKEN is empty. "
            "Add it in Add-ons → Secrets, then re-run."
        )
    ngrok.set_auth_token(token)

    data_dir = os.environ.get("PIPERAG_DATA_DIR", "/kaggle/working/rag_data")
    os.environ["PIPERAG_DATA_DIR"] = data_dir
    os.environ.setdefault("PIPERAG_NPROBE", "64")
    os.environ.setdefault("PIPERAG_LOAD_ON_START", "1")

    backend_dir = os.environ.get("PIPERAG_BACKEND_DIR", "/kaggle/working/piperag_backend")
    if backend_dir not in sys.path:
        sys.path.insert(0, backend_dir)

    public = ngrok.connect(8000, bind_tls=True)
    print("NGROK_PUBLIC_URL", public.public_url)
    print("Set this URL as the API base in the dashboard playground.")

    def run():
        uvicorn.run("app:app", host="0.0.0.0", port=8000, log_level="info")

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    while True:
        time.sleep(60)
        print("still serving", public.public_url, flush=True)


if __name__ == "__main__":
    main()
