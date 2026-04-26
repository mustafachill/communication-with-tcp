import socket
import threading
import os
import base64
from datetime import datetime
from protocol import send_message, receive_message, make_message

HOST = "127.0.0.1"
PORT = 5050
RECEIVED_FILES_DIR = "received_files"

running = True
username = None
current_category = None


def set_terminal_title(title):
    print(f"\033]0;{title}\007", end="", flush=True)


def get_time():
    return datetime.now().strftime("%H:%M:%S")


def clear_input_line():
    print("\033[F\033[K", end="", flush=True)


def switch_category(category):
    global current_category
    if category != current_category:
        current_category = category
        print(f"\n* {category} *")


def print_help():
    print("\n--- Commands ---")
    print("  (just type)              Send message to everyone")
    print("  /dm username message     Send direct message")
    print("  /users                   List online users")
    print("  /group create name       Create a group")
    print("  /group join name         Join a group")
    print("  /group leave name        Leave a group")
    print("  /group list              List all groups")
    print("  /gmsg groupname message  Send message to group")
    print("  /file username filepath  Send file to user (max 5MB)")
    print("  /history                 General chat history")
    print("  /history username        DM history with user")
    print("  /history group name      Group chat history")
    print("  /help                    Show this help")
    print("  /quit                    Disconnect")
    print("----------------\n")


def safe_send(sock, msg):
    global running
    try:
        send_message(sock, msg)
        return True
    except (BrokenPipeError, ConnectionResetError, OSError) as e:
        print(f"\n[Error] Could not send message: {e}")
        running = False
        return False


def receive_loop(sock, file_obj):
    global running

    while running:
        try:
            msg = receive_message(file_obj)
            if msg is None:
                print("\nDisconnected from server.")
                running = False
                break

            msg_type = msg["type"]
            timestamp = msg.get("timestamp", "")
            time_short = timestamp.split(" ")[1] if " " in timestamp else timestamp

            if msg_type == "chat":
                sender = msg["sender"]
                text = msg["data"]["message"]
                switch_category("general chat")
                print(f"[{time_short}] ({sender}): {text}")

            elif msg_type == "dm":
                sender = msg["sender"]
                text = msg["data"]["message"]
                switch_category(f"{sender} dm chat")
                print(f"[{time_short}] {sender}: {text}")

            elif msg_type == "group_msg":
                sender = msg["sender"]
                group = msg["data"]["group_name"]
                text = msg["data"]["message"]
                switch_category(f"{group} chat")
                print(f"[{time_short}] {group} ({sender}): {text}")

            elif msg_type == "user_list":
                users = msg["data"]["users"]
                print(f"\nOnline users: {', '.join(users)}")

            elif msg_type == "group_list_response":
                group_info = msg["data"]["groups"]
                if not group_info:
                    print("\nNo groups available.")
                else:
                    print("\n--- Groups ---")
                    for gname, members in group_info.items():
                        print(f"  {gname}: {', '.join(members)}")
                    print("--------------")

            elif msg_type == "file_recv":
                sender = msg["data"]["from"]
                filename = msg["data"]["filename"]
                filedata = base64.b64decode(msg["data"]["filedata"])

                if not os.path.exists(RECEIVED_FILES_DIR):
                    os.makedirs(RECEIVED_FILES_DIR)

                filepath = os.path.join(RECEIVED_FILES_DIR, filename)
                with open(filepath, "wb") as f:
                    f.write(filedata)

                print(f"\n[{time_short}] File received from {sender}: {filename}")

            elif msg_type == "history_data":
                messages = msg["data"]["messages"]
                if not messages:
                    print("\nNo history found.")
                else:
                    print("\n--- Chat History ---")
                    for m in messages:
                        print(f"  [{m['timestamp']}] {m['sender']}: {m['message']}")
                    print("--------------------")

            elif msg_type == "info":
                print(f"\n[Server] {msg['data']['message']}")

            elif msg_type == "error":
                print(f"\n[Error] {msg['data']['message']}")

            elif msg_type in ("login_ok", "login_fail"):
                pass

        except Exception:
            if running:
                print("\nConnection lost.")
                running = False
            break


def send_file(sock, target, filepath):
    if not os.path.exists(filepath):
        print("File not found.")
        return

    file_size = os.path.getsize(filepath)
    if file_size > 5 * 1024 * 1024:
        print("File too large. Maximum size is 5 MB.")
        return

    with open(filepath, "rb") as f:
        filedata = base64.b64encode(f.read()).decode()

    filename = os.path.basename(filepath)
    msg = make_message("file", username, {
        "to": target,
        "filename": filename,
        "filedata": filedata
    })
    safe_send(sock, msg)


def handle_input(sock):
    global running

    while running:
        try:
            text = input("")
        except (EOFError, KeyboardInterrupt):
            running = False
            break

        if not text.strip():
            continue

        text = text.strip()

        if text == "/quit":
            running = False
            break

        elif text == "/help":
            print_help()

        elif text == "/users":
            msg = make_message("users", username, {})
            if not safe_send(sock, msg):
                break

        elif text.startswith("/dm "):
            parts = text.split(" ", 2)
            if len(parts) < 3:
                print("Usage: /dm username message")
                continue
            target = parts[1]
            message = parts[2]
            msg = make_message("dm", username, {"to": target, "message": message})
            if not safe_send(sock, msg):
                break
            clear_input_line()
            switch_category(f"{target} dm chat")
            print(f"[{get_time()}] (you): {message}")

        elif text.startswith("/group "):
            parts = text.split(" ", 2)
            if len(parts) < 2:
                print("Usage: /group create|join|leave|list name")
                continue

            action = parts[1]

            if action == "create" and len(parts) == 3:
                msg = make_message("group_create", username, {"group_name": parts[2]})
                if not safe_send(sock, msg):
                    break
            elif action == "join" and len(parts) == 3:
                msg = make_message("group_join", username, {"group_name": parts[2]})
                if not safe_send(sock, msg):
                    break
            elif action == "leave" and len(parts) == 3:
                msg = make_message("group_leave", username, {"group_name": parts[2]})
                if not safe_send(sock, msg):
                    break
            elif action == "list":
                msg = make_message("group_list", username, {})
                if not safe_send(sock, msg):
                    break
            else:
                print("Usage: /group create|join|leave|list name")

        elif text.startswith("/gmsg "):
            parts = text.split(" ", 2)
            if len(parts) < 3:
                print("Usage: /gmsg groupname message")
                continue
            group_name = parts[1]
            message = parts[2]
            msg = make_message("group_msg", username, {"group_name": group_name, "message": message})
            if not safe_send(sock, msg):
                break
            clear_input_line()
            switch_category(f"{group_name} chat")
            print(f"[{get_time()}] {group_name} (you): {message}")

        elif text.startswith("/file "):
            parts = text.split(" ", 2)
            if len(parts) < 3:
                print("Usage: /file username filepath")
                continue
            target = parts[1]
            filepath = parts[2]
            send_file(sock, target, filepath)

        elif text.startswith("/history"):
            parts = text.split(" ")
            if len(parts) == 1:
                target = "general"
            elif len(parts) == 2:
                target = parts[1]
            elif len(parts) == 3 and parts[1] == "group":
                target = f"group_{parts[2]}"
            else:
                print("Usage: /history username | /history group name")
                continue

            msg = make_message("history", username, {"target": target})
            if not safe_send(sock, msg):
                break

        else:
            msg = make_message("chat", username, {"message": text})
            if not safe_send(sock, msg):
                break
            clear_input_line()
            switch_category("general chat")
            print(f"[{get_time()}] (you): {text}")


def authenticate(sock, file_obj):
    global username

    while True:
        try:
            print("\n1) Register")
            print("2) Login")
            choice = input("Choose (1/2): ").strip()

            if choice not in ("1", "2"):
                print("Invalid choice.")
                continue

            uname = input("Username: ").strip()
            passwd = input("Password: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nCancelled.")
            return False

        if not uname or not passwd:
            print("Username and password cannot be empty.")
            continue

        if choice == "1":
            msg = make_message("register", uname, {"username": uname, "password": passwd})
        else:
            msg = make_message("login", uname, {"username": uname, "password": passwd})

        if not safe_send(sock, msg):
            return False

        try:
            response = receive_message(file_obj)
        except (ConnectionResetError, OSError) as e:
            print(f"Connection lost: {e}")
            return False
        except KeyboardInterrupt:
            print("\nCancelled.")
            return False
        except Exception as e:
            print(f"Invalid response from server: {e}")
            return False

        if response is None:
            print("Connection closed by server.")
            return False

        if response["type"] == "login_ok":
            print(response["data"]["message"])
            if choice == "1":
                print("Now please login with your credentials.")
                continue
            username = uname
            set_terminal_title(username)
            return True
        else:
            print(response["data"]["message"])


def main():
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(5)

    try:
        sock.connect((HOST, PORT))
    except (ConnectionRefusedError, socket.timeout, OSError) as e:
        print(f"Could not connect to server ({e}). Make sure server is running.")
        sock.close()
        return

    file_obj = sock.makefile("r")

    try:
        welcome = receive_message(file_obj)
    except socket.timeout:
        print("Server did not respond in time. It may not be a chat server, or it is unreachable.")
        sock.close()
        return
    except Exception as e:
        print(f"Failed to read server welcome: {e}")
        sock.close()
        return

    if welcome is None or welcome.get("type") != "welcome":
        print("Did not receive a valid welcome from server. Aborting.")
        sock.close()
        return

    sock.settimeout(None)
    print(f"Connected to {HOST}:{PORT}")
    print(f"[Server] {welcome['data']['message']}")

    try:
        if not authenticate(sock, file_obj):
            sock.close()
            return
    except KeyboardInterrupt:
        print("\nCancelled.")
        sock.close()
        return

    print_help()

    recv_thread = threading.Thread(target=receive_loop, args=(sock, file_obj))
    recv_thread.daemon = True
    recv_thread.start()

    try:
        handle_input(sock)
    except KeyboardInterrupt:
        pass

    try:
        sock.close()
    except Exception:
        pass
    print("Disconnected.")


if __name__ == "__main__":
    main()
