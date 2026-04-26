import socket
import threading
import json
import hashlib
import os
from protocol import send_message, receive_message, make_message

HOST = "127.0.0.1"
PORT = 5050

clients = {}
groups = {}
registered_users = {}
lock = threading.Lock()

HISTORY_DIR = "chat_history"
USERS_FILE = "users.json"


def load_users():
    global registered_users
    if os.path.exists(USERS_FILE):
        with open(USERS_FILE, "r") as f:
            registered_users = json.load(f)


def save_users():
    with open(USERS_FILE, "w") as f:
        json.dump(registered_users, f, indent=2)


def hash_password(password):
    return hashlib.sha256(password.encode()).hexdigest()


def save_to_history(channel, sender, message):
    if not os.path.exists(HISTORY_DIR):
        os.makedirs(HISTORY_DIR)

    filepath = os.path.join(HISTORY_DIR, f"{channel}.json")

    history = []
    if os.path.exists(filepath):
        with open(filepath, "r") as f:
            history = json.load(f)

    history.append({
        "sender": sender,
        "timestamp": message["timestamp"],
        "message": message["data"]["message"]
    })

    with open(filepath, "w") as f:
        json.dump(history, f, indent=2)


def get_history(channel, limit=50):
    filepath = os.path.join(HISTORY_DIR, f"{channel}.json")
    if not os.path.exists(filepath):
        return []
    with open(filepath, "r") as f:
        history = json.load(f)
    return history[-limit:]


def get_dm_channel(user1, user2):
    names = sorted([user1, user2])
    return f"dm_{names[0]}_{names[1]}"


def broadcast(message, exclude=None):
    with lock:
        for username, client_info in clients.items():
            if username != exclude:
                try:
                    send_message(client_info["socket"], message)
                except:
                    pass


def send_to_user(username, message):
    with lock:
        if username in clients:
            try:
                send_message(clients[username]["socket"], message)
                return True
            except:
                return False
    return False


def handle_client(conn, addr):
    file_obj = conn.makefile("r")
    username = None

    try:
        send_message(conn, make_message("welcome", "server",
                                        {"message": "Connected to chat server"}))
    except Exception:
        conn.close()
        return

    try:
        while True:
            msg = receive_message(file_obj)
            if msg is None:
                return

            if msg["type"] == "register":
                uname = msg["data"]["username"]
                passwd = msg["data"]["password"]

                with lock:
                    if uname in registered_users:
                        send_message(conn, make_message("login_fail", "server",
                                                        {"message": "Username already exists"}))
                        continue

                    registered_users[uname] = hash_password(passwd)
                    save_users()
                    send_message(conn, make_message("login_ok", "server",
                                                    {"message": "Registration successful. You can now login."}))

            elif msg["type"] == "login":
                uname = msg["data"]["username"]
                passwd = msg["data"]["password"]

                with lock:
                    if uname not in registered_users:
                        send_message(conn, make_message("login_fail", "server",
                                                        {"message": "User not found"}))
                        continue

                    if registered_users[uname] != hash_password(passwd):
                        send_message(conn, make_message("login_fail", "server",
                                                        {"message": "Wrong password"}))
                        continue

                    if uname in clients:
                        send_message(conn, make_message("login_fail", "server",
                                                        {"message": "User already logged in"}))
                        continue

                    username = uname
                    clients[username] = {"socket": conn, "file": file_obj}

                send_message(conn, make_message("login_ok", "server",
                                                {"message": f"Welcome {username}!"}))
                broadcast(make_message("info", "server",
                                       {"message": f"{username} joined the chat"}), exclude=username)
                break

            else:
                send_message(conn, make_message("error", "server",
                                                {"message": "Please login or register first"}))

        while True:
            msg = receive_message(file_obj)
            if msg is None:
                break

            if msg["type"] == "chat":
                out_msg = make_message("chat", username, msg["data"])
                broadcast(out_msg, exclude=username)
                save_to_history("general", username, out_msg)

            elif msg["type"] == "dm":
                target = msg["data"]["to"]
                dm_msg = make_message("dm", username, msg["data"])

                if not send_to_user(target, dm_msg):
                    send_message(conn, make_message("error", "server",
                                                    {"message": f"User '{target}' is not online"}))
                else:
                    channel = get_dm_channel(username, target)
                    save_to_history(channel, username, dm_msg)

            elif msg["type"] == "users":
                with lock:
                    user_list = list(clients.keys())
                send_message(conn, make_message("user_list", "server",
                                                {"users": user_list}))

            elif msg["type"] == "group_create":
                group_name = msg["data"]["group_name"]
                with lock:
                    if group_name in groups:
                        send_message(conn, make_message("error", "server",
                                                        {"message": f"Group '{group_name}' already exists"}))
                    else:
                        groups[group_name] = {username}
                        send_message(conn, make_message("info", "server",
                                                        {"message": f"Group '{group_name}' created"}))

            elif msg["type"] == "group_join":
                group_name = msg["data"]["group_name"]
                with lock:
                    if group_name not in groups:
                        send_message(conn, make_message("error", "server",
                                                        {"message": f"Group '{group_name}' does not exist"}))
                    else:
                        groups[group_name].add(username)
                        send_message(conn, make_message("info", "server",
                                                        {"message": f"You joined '{group_name}'"}))

            elif msg["type"] == "group_leave":
                group_name = msg["data"]["group_name"]
                with lock:
                    if group_name in groups and username in groups[group_name]:
                        groups[group_name].discard(username)
                        if not groups[group_name]:
                            del groups[group_name]
                        send_message(conn, make_message("info", "server",
                                                        {"message": f"You left '{group_name}'"}))
                    else:
                        send_message(conn, make_message("error", "server",
                                                        {"message": "You are not in that group"}))

            elif msg["type"] == "group_msg":
                group_name = msg["data"]["group_name"]
                with lock:
                    if group_name not in groups:
                        send_message(conn, make_message("error", "server",
                                                        {"message": f"Group '{group_name}' does not exist"}))
                        continue
                    if username not in groups[group_name]:
                        send_message(conn, make_message("error", "server",
                                                        {"message": "You are not in this group"}))
                        continue
                    members = list(groups[group_name])

                out_msg = make_message("group_msg", username, msg["data"])
                for member in members:
                    if member != username:
                        send_to_user(member, out_msg)

                save_to_history(f"group_{group_name}", username, out_msg)

            elif msg["type"] == "group_list":
                with lock:
                    group_info = {}
                    for gname, members in groups.items():
                        group_info[gname] = list(members)
                send_message(conn, make_message("group_list_response", "server",
                                                {"groups": group_info}))

            elif msg["type"] == "file":
                target = msg["data"]["to"]
                file_msg = make_message("file_recv", username, {
                    "from": username,
                    "filename": msg["data"]["filename"],
                    "filedata": msg["data"]["filedata"]
                })

                if not send_to_user(target, file_msg):
                    send_message(conn, make_message("error", "server",
                                                    {"message": f"User '{target}' is not online"}))
                else:
                    send_message(conn, make_message("info", "server",
                                                    {"message": f"File sent to {target}"}))

            elif msg["type"] == "history":
                target = msg["data"].get("target", "general")

                if target == "general":
                    channel = "general"
                elif target.startswith("group_"):
                    channel = target
                else:
                    channel = get_dm_channel(username, target)
                    if not os.path.exists(os.path.join(HISTORY_DIR, f"{channel}.json")):
                        group_channel = f"group_{target}"
                        if os.path.exists(os.path.join(HISTORY_DIR, f"{group_channel}.json")):
                            channel = group_channel

                history = get_history(channel)
                send_message(conn, make_message("history_data", "server",
                                                {"messages": history}))

    except Exception as e:
        pass

    finally:
        if username:
            with lock:
                if username in clients:
                    del clients[username]
                for gname in list(groups.keys()):
                    groups[gname].discard(username)
                    if not groups[gname]:
                        del groups[gname]

            broadcast(make_message("info", "server",
                                   {"message": f"{username} left the chat"}))

        file_obj.close()
        conn.close()


def main():
    load_users()

    if not os.path.exists(HISTORY_DIR):
        os.makedirs(HISTORY_DIR)

    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind((HOST, PORT))
    server.listen(5)

    print(f"\033]0;Server\007", end="", flush=True)
    print(f"Server started on {HOST}:{PORT}")

    try:
        while True:
            conn, addr = server.accept()
            print(f"New connection from {addr}")
            thread = threading.Thread(target=handle_client, args=(conn, addr))
            thread.daemon = True
            thread.start()
    except KeyboardInterrupt:
        print("\nServer shutting down...")
    finally:
        server.close()


if __name__ == "__main__":
    main()
