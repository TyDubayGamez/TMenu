"""Builds the encrypted account blob for tabs/edit_skater/upload_creds.py."""
import getpass
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
from tabs.edit_skater import upload_creds  # noqa: E402

TARGET = os.path.join(ROOT, "tabs", "edit_skater", "upload_creds.py")


def ask(label, default=None, secret=False):
    prompt = f"{label}" + (f" [{default}]" if default else "") + ": "
    value = (getpass.getpass(prompt) if secret else input(prompt)).strip()
    return value or default or ""


def main():
    """Main."""
    data = {
        "npid": ask("RPCN NPID"),
        "password": ask("RPCN password", secret=True),
        "token": ask("RPCN token", secret=True),
        "rpcn": ask("RPCN host:port", "np.rpcs3.net:31313"),
        "blaze": ask("Blaze host:port", "172.237.109.212:42100"),
        "upload": ask("Upload URL", "http://172.237.109.212/uploadtexture"),
        "region": ask("Region (us/eu)", "us"),
    }
    if not (data["npid"] and data["password"] and data["token"]):
        sys.exit("NPID, password and token are all required.")
    blob = upload_creds.encrypt_payload(data)
    wrapped = "\n".join(blob[i:i + 76] for i in range(0, len(blob), 76))
    with open(TARGET, "r", encoding="utf-8") as f:
        src = f.read()
    new_src, n = re.subn(r'_BLOB = """.*?"""', lambda m: f'_BLOB = """\n{wrapped}\n"""', src, flags=re.S)
    if n != 1:
        sys.exit("Couldn't find _BLOB in upload_creds.py")
    with open(TARGET, "w", encoding="utf-8") as f:
        f.write(new_src)
    print("Done - round trip:", "ok" if _check(wrapped, data) else "FAILED")


def _check(wrapped, data):
    return upload_creds.decrypt_payload(wrapped) == data


if __name__ == "__main__":
    main()
