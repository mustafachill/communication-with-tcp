import json
import base64
from datetime import datetime
from crypto import xor_encrypt, xor_decrypt

SECRET_KEY = "networkproject2026"


def send_message(sock, msg_dict):
    json_str = json.dumps(msg_dict)
    encrypted = xor_encrypt(json_str.encode(), SECRET_KEY)
    encoded = base64.b64encode(encrypted).decode() + "\n"
    sock.sendall(encoded.encode())


def receive_message(file_obj):
    line = file_obj.readline()
    if not line:
        return None
    line = line.strip()
    if not line:
        return None
    decoded = base64.b64decode(line)
    decrypted = xor_decrypt(decoded, SECRET_KEY)
    return json.loads(decrypted.decode())


def make_message(msg_type, sender, data):
    return {
        "type": msg_type,
        "sender": sender,
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "data": data
    }
