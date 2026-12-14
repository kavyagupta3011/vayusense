"""Read the PurpleAir and OpenAQ API keys from Vault, or from .env if Vault is not used.

To use Vault, start a short token that can only read these keys and export it:

    export VAULT_TOKEN=$(docker exec -e VAULT_TOKEN=<root token> vault \
        vault token create -policy=data-tools -ttl=1h -field=token)

Without VAULT_TOKEN the key is read from .env, as before.
"""

import os

import requests
from dotenv import load_dotenv

VAULT_ADDR = os.getenv("VAULT_ADDR", "http://127.0.0.1:8200")
VAULT_PATH = "secret/data/vayusense/data-apis"


def read_from_vault(name):
    token = os.getenv("VAULT_TOKEN")
    if not token:
        return None
    try:
        response = requests.get(f"{VAULT_ADDR}/v1/{VAULT_PATH}", headers={"X-Vault-Token": token}, timeout=5)
        response.raise_for_status()
    except requests.RequestException as error:
        print(f"Could not read {name} from Vault ({error}), trying .env")
        return None
    # Keys are stored in lower case in Vault, for example purpleair_api_key
    return response.json()["data"]["data"].get(name.lower())


def get_api_key(name):
    key = read_from_vault(name)
    if key:
        print(f"{name} read from Vault")
        return key
    load_dotenv()
    key = os.getenv(name)
    if not key:
        raise SystemExit(f"{name} is missing. Put it in Vault (secret/vayusense/data-apis) or in .env")
    return key
