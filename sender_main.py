import os
import sys
import socket
import subprocess
import threading
import json
import time
import re
import pyfiglet

from kivy.app import App
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.gridlayout import GridLayout
from kivy.uix.label import Label
from kivy.uix.textinput import TextInput
from kivy.uix.button import Button
from kivy.clock import mainthread
from kivy.core.window import Window
from kivy.uix.progressbar import ProgressBar


try:
    from plyer import filechooser
except ImportError:
    filechooser = None


PORT = 65432
BUFFER_SIZE = 4096
CONFIG_FILE = 'sharer_config.json'


def get_local_ip():
    print("--- Searching for local IP address ---")
    candidate_ips_with_names = []

    vpn_keywords = ['vpn', 'tap', 'tun', 'virtual', 'nord', 'openvpn', 'anyconnect', 'globalprotect', 'cisco']

    try:
        if sys.platform == "win32":
            print("Windows detected.")
            result = subprocess.run(['ipconfig'], capture_output=True, text=True, check=True, encoding='cp866', errors='ignore')
            output = result.stdout
            print("\n'ipconfig' output:")

            ip_pattern = re.compile(r'192\.168\.\d{1,3}\.\d{1,3}')

            adapter_name_pattern = re.compile(r'([^\n:]+?):')

            lines = output.splitlines()
            current_adapter_name = "unknown adapter"

            for line in lines:

                adapter_match = adapter_name_pattern.search(line)
                if adapter_match:
                    current_adapter_name = adapter_match.group(1).strip().lower()


                ip_match = ip_pattern.search(line)
                if ip_match:
                    ip_address = ip_match.group(0)
                    candidate_ips_with_names.append((ip_address, current_adapter_name))
                    print(f"  Found IP: {ip_address} for adapter: {current_adapter_name}")

        elif sys.platform == "darwin" or sys.platform.startswith("linux"):
            print(f"{sys.platform} detected.")
            try:
                result = subprocess.run(['ip', 'addr', 'show'], capture_output=True, text=True, check=True, encoding='utf-8', errors='ignore')
                output = result.stdout
                print("\n'ip addr show' output:")

                interface_pattern = re.compile(r'^\d+:\s*([a-zA-Z0-9_]+):')
                inet_pattern = re.compile(r'inet\s+(192\.168\.\d{1,3}\.\d{1,3})/\d{1,2}')

                current_interface_name = ""
                for line in output.splitlines():
                    interface_match = interface_pattern.search(line)
                    if interface_match:
                        current_interface_name = interface_match.group(1).strip().lower()
                        print(f"  Found interface: {current_interface_name}")
                        continue

                    ip_match = inet_pattern.search(line)
                    if ip_match:
                        ip_address = ip_match.group(1)
                        candidate_ips_with_names.append((ip_address, current_interface_name))
                        print(f"  Found IP: {ip_address} for interface: {current_interface_name}")

            except FileNotFoundError:
                print("Command 'ip' not found, trying 'ifconfig'.")
                result = subprocess.run(['ifconfig'], capture_output=True, text=True, check=True, encoding='utf-8', errors='ignore')
                output = result.stdout
                print("\n'ifconfig' output:")
                print(output)

                interface_pattern = re.compile(r'^([a-zA-Z0-9_]+):')
                inet_pattern = re.compile(r'inet\s+(192\.168\.\d{1,3}\.\d{1,3})')

                current_interface_name = ""
                for line in output.splitlines():
                    interface_match = interface_pattern.search(line)
                    if interface_match:
                        current_interface_name = interface_match.group(1).strip().lower()
                        print(f"  Found interface: {current_interface_name}")
                        continue

                    ip_match = inet_pattern.search(line)
                    if ip_match:
                        ip_address = ip_match.group(1)
                        candidate_ips_with_names.append((ip_address, current_interface_name))
                        print(f"  Found IP: {ip_address} for interface: {current_interface_name}")
    except Exception as e:
        print(f"Error executing system commands: {e}")
        pass

    print(f"\nCollected candidate IPs with names: {candidate_ips_with_names}")


    non_vpn_ips = []
    vpn_ips = []
    for ip, name in candidate_ips_with_names:
        is_vpn = False
        for keyword in vpn_keywords:
            if keyword in name:
                is_vpn = True
                print(f"  IP {ip} (interface '{name}') identified as VPN-related via keyword '{keyword}'.")
                break
        if is_vpn:
            vpn_ips.append(ip)
        else:
            non_vpn_ips.append(ip)

    print(f"Non-VPN IPs: {non_vpn_ips}")
    print(f"VPN IPs: {vpn_ips}")

    if non_vpn_ips:
        final_ip = non_vpn_ips[0]
        print(f"Returning non-VPN IP: {final_ip}")
        return final_ip
    elif vpn_ips:
        final_ip = vpn_ips[0]
        print(f"No non-VPN IPs found, returning VPN IP: {final_ip}")
        return final_ip
    else:
        print("No 192.168.x.x IP address found, returning 127.0.0.1.")
        return '127.0.0.1'

class FileSharerApp(App):

    COLOR_BACKGROUND = (30/255, 30/255, 30/255, 1)
    COLOR_TEXT = (212/255, 212/255, 212/255, 1)
    COLOR_INPUT_BG = (60/255, 60/255, 60/255, 1)
    COLOR_INPUT_BG_READONLY = (45/255, 45/255, 45/255, 1)
    COLOR_BUTTON_NEUTRAL = (60/255, 60/255, 60/255, 1)
    COLOR_BLUE = (0/255, 122/255, 204/255, 1)
    COLOR_GREEN = (106/255, 153/255, 85/255, 1)
    COLOR_RED = (244/255, 71/255, 71/255, 1)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.is_server_running = False
        self.server_thread = None
        self.app_config = self._load_config_data()

    def build(self):
        Window.size = (1000, 400)
        Window.clearcolor = self.COLOR_BACKGROUND
        self.title = 'Quick File Sharer by satifiedx'

        self.main_layout = BoxLayout(orientation='vertical', padding=20, spacing=15)

        # Local IP Display
        ip_layout = BoxLayout(size_hint_y=None, height=40)
        ip_layout.add_widget(Label(text='This computer\'s IP address:', size_hint_x=0.6, color=self.COLOR_TEXT))
        self.local_ip_input = TextInput(
            text=get_local_ip(),
            readonly=True,
            multiline=False,
            background_color=self.COLOR_INPUT_BG_READONLY,
            foreground_color=self.COLOR_TEXT
        )
        ip_layout.add_widget(self.local_ip_input)
        self.main_layout.add_widget(ip_layout)

        # Settings: Target IP and Save Folder
        settings_layout = GridLayout(cols=2, size_hint_y=None, height=80, spacing=10)

        settings_layout.add_widget(Label(text='Recipient IP address:', color=self.COLOR_TEXT))

        initial_ip = self.app_config.get('target_ip') or '192.168.0.'
        self.target_ip_input = TextInput(
            multiline=False,
            text=initial_ip,
            hint_text='Enter the second PC\'s IP',
            background_color=self.COLOR_INPUT_BG,
            foreground_color=self.COLOR_TEXT
        )
        settings_layout.add_widget(self.target_ip_input)

        settings_layout.add_widget(Label(text='Folder to save:', color=self.COLOR_TEXT))

        # Save Folder Buttons Layout
        folder_buttons_layout = BoxLayout(spacing=10)
        self.save_folder_button = Button(
            text='Choose save folder...',
            background_color=self.COLOR_BUTTON_NEUTRAL,
            background_normal='',
            color=self.COLOR_TEXT
        )
        self.save_folder_button.bind(on_press=self.choose_save_folder)
        folder_buttons_layout.add_widget(self.save_folder_button)

        self.open_folder_button = Button(
            text='Open folder',
            disabled=True,
            background_color=self.COLOR_BUTTON_NEUTRAL,
            background_normal='',
            color=self.COLOR_TEXT
        )
        self.open_folder_button.bind(on_press=self.open_save_folder)
        folder_buttons_layout.add_widget(self.open_folder_button)

        settings_layout.add_widget(folder_buttons_layout)
        self.main_layout.add_widget(settings_layout)

        self.save_folder_path = self.app_config.get('save_folder', '')
        folder_text = self.save_folder_path if self.save_folder_path else 'Folder not selected'
        self.save_folder_label = Label(text=folder_text, size_hint_y=None, height=20, color=self.COLOR_TEXT)
        self.main_layout.add_widget(self.save_folder_label)

        # Enable Open Folder button if a path is already configured
        self.open_folder_button.disabled = not bool(self.save_folder_path)

        # Action Buttons
        actions_layout = BoxLayout(size_hint_y=None, height=50, spacing=10)
        self.receive_button = Button(
            text='I am Receiver',
            background_color=self.COLOR_BLUE,
            background_normal='',
            color=self.COLOR_TEXT
        )
        self.receive_button.bind(on_press=self.toggle_receiver_mode)
        actions_layout.add_widget(self.receive_button)

        self.send_button = Button(
            text='Send File(s)',
            background_color=self.COLOR_GREEN,
            background_normal='',
            color=self.COLOR_TEXT
        )
        self.send_button.bind(on_press=self.choose_files_to_send)
        actions_layout.add_widget(self.send_button)
        self.main_layout.add_widget(actions_layout)

        self.progress_bar = ProgressBar(max=100, value=0, size_hint_y=None, height=20)
        self.main_layout.add_widget(self.progress_bar)

        self.status_label = Label(text='Ready!', size_hint_y=0.3, halign='center', color=self.COLOR_TEXT)
        self.main_layout.add_widget(self.status_label)

        Window.bind(on_drop_file=self.on_file_drop)

        return self.main_layout

    def on_stop(self):
        self.is_server_running = False
        if self.server_thread:
            # Give server thread a chance to terminate gracefully
            self.server_thread.join(timeout=1)
        self._save_config()

    def _load_config_data(self):
        if os.path.exists(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, 'r') as f:
                    return json.load(f)
            except Exception:
                # Handle corrupted or malformed config file
                return {}
        return {}

    def _save_config(self):
        config = {
            'target_ip': self.target_ip_input.text,
            'save_folder': self.save_folder_path
        }
        with open(CONFIG_FILE, 'w') as f:
            json.dump(config, f)

    def choose_save_folder(self, instance):
        if not filechooser:
            self.update_status("Error: 'plyer' library not found. File chooser unavailable.")
            return
        try:
            path = filechooser.choose_dir(title="Choose folder to save files")
            if path:
                self.save_folder_path = path[0]
                self.save_folder_label.text = self.save_folder_path
                self.open_folder_button.disabled = False
        except Exception as e:
            self.update_status(f"Failed to choose folder: {e}")

    def open_save_folder(self, instance):
        if not self.save_folder_path or not os.path.isdir(self.save_folder_path):
            self.update_status("Error: Folder not selected or does not exist.")
            return

        try:
            if sys.platform == "win32":
                os.startfile(self.save_folder_path)
            elif sys.platform == "darwin":
                subprocess.run(["open", self.save_folder_path])
            else:
                subprocess.run(["xdg-open", self.save_folder_path])
        except Exception as e:
            self.update_status(f"Failed to open folder: {e}")

    def on_file_drop(self, window, path, x, y):
        filepath = path.decode('utf-8')
        if os.path.isfile(filepath):
            if not self.target_ip_input.text:
                self.update_status("Enter recipient IP before dragging a file.")
                return
            threading.Thread(target=self.send_files_logic, args=([filepath],)).start()
        else:
            self.update_status("Only files can be dragged, not folders.")

    def choose_files_to_send(self, instance):
        if not self.target_ip_input.text:
            self.update_status("Enter recipient IP")
            return
        if not filechooser:
            self.update_status("Error: 'plyer' library not found. File chooser unavailable.")
            return
        try:
            paths = filechooser.open_file(title="Choose files to send", multiple=True)
            if paths:
                threading.Thread(target=self.send_files_logic, args=(paths,)).start()
        except Exception as e:
            self.update_status(f"Failed to choose files: {e}")

    def toggle_receiver_mode(self, instance):
        if self.is_server_running:
            self.is_server_running = False
            self.update_status("Stopping server...")
        else:
            if not self.save_folder_path:
                self.update_status("Error: Please select a save folder first!")
                return
            self.is_server_running = True
            self.server_thread = threading.Thread(target=self.receive_files_logic)
            self.server_thread.daemon = True # Allows the app to close even if thread is running
            self.server_thread.start()

    @mainthread
    def update_status(self, text):
        self.status_label.text = text

    @mainthread
    def update_progress(self, value):
        self.progress_bar.value = value

    @mainthread
    def set_receiver_ui_state(self, is_running):
        if is_running:
            self.receive_button.text = 'Stop Receiving'
            self.receive_button.background_color = self.COLOR_RED
            self.send_button.disabled = True
            self.target_ip_input.disabled = True
            self.save_folder_button.disabled = True # Disable folder selection when server is active
            self.open_folder_button.disabled = True # Also disable opening the folder to prevent conflicts
        else:
            self.receive_button.text = 'I am Receiver'
            self.receive_button.background_color = self.COLOR_BLUE
            self.send_button.disabled = False
            self.target_ip_input.disabled = False
            self.save_folder_button.disabled = False
            # Re-enable open folder button only if a path is set
            self.open_folder_button.disabled = not bool(self.save_folder_path)


    def send_files_logic(self, filepaths):
        target_ip = self.target_ip_input.text
        total_files = len(filepaths)
        all_files_sent_successfully = True

        for i, filepath in enumerate(filepaths):
            filename = os.path.basename(filepath)

            if not os.path.exists(filepath):
                self.update_status(f"Error: File '{filename}' not found. Skipping.")
                all_files_sent_successfully = False
                continue

            filesize = os.path.getsize(filepath)

            self.update_status(f"Connecting to {target_ip} to send {filename} ({i+1}/{total_files})...")
            self.update_progress(0)

            try:
                with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                    s.connect((target_ip, PORT))

                    metadata_str = f"{filename}|{filesize}"
                    metadata_bytes = metadata_str.encode('utf-8')
                    metadata_length = len(metadata_bytes)
                    # Send metadata length (4 bytes, big-endian)
                    s.sendall(metadata_length.to_bytes(4, 'big'))

                    # Send metadata
                    s.sendall(metadata_bytes)

                    with open(filepath, "rb") as f:
                        sent_bytes = 0
                        while True:
                            bytes_read = f.read(BUFFER_SIZE)
                            if not bytes_read: break # End of file
                            s.sendall(bytes_read)
                            sent_bytes += len(bytes_read)
                            progress = (sent_bytes / filesize) * 100
                            self.update_status(f"Sending {filename} ({i+1}/{total_files}): {progress:.1f}%")
                            self.update_progress(progress)
                self.update_status(f"File {filename} ({i+1}/{total_files}) successfully sent!")
                self.update_progress(100)
                time.sleep(0.1) # Brief pause to show 100%
            except Exception as e:
                self.update_status(f"Error sending {filename}: {e}")
                all_files_sent_successfully = False
                break # Stop sending further files if one fails

        self.update_progress(0)
        if total_files > 0:
            if all_files_sent_successfully:
                self.update_status("All files sent successfully!")
            else:
                self.update_status("Sending completed with errors or interrupted.")
        else:
            self.update_status("Ready!")


    def receive_files_logic(self):
        self.set_receiver_ui_state(True)
        host_ip = '0.0.0.0' # Listen on all available interfaces
        server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            server_socket.bind((host_ip, PORT))
            server_socket.listen()
            server_socket.settimeout(1.0) # Timeout for accept, allows checking self.is_server_running
            self.update_status(f"Server is running. Waiting for files on {self.local_ip_input.text}:{PORT}...")
            self.update_progress(0)

            while self.is_server_running:
                try:
                    conn, addr = server_socket.accept()
                    with conn:
                        self.update_status(f"Connected from: {addr[0]}")

                        # Receive metadata length
                        metadata_length_bytes = conn.recv(4)
                        if not metadata_length_bytes:
                            self.update_status("Error: Failed to receive metadata length.")
                            continue
                        metadata_length = int.from_bytes(metadata_length_bytes, 'big')

                        # Receive metadata
                        metadata_bytes = b''
                        while len(metadata_bytes) < metadata_length:
                            packet = conn.recv(metadata_length - len(metadata_bytes))
                            if not packet:
                                self.update_status("Error: Incomplete metadata received.")
                                break
                            metadata_bytes += packet

                        if len(metadata_bytes) != metadata_length:
                            self.update_status("Error: Received incorrect metadata length.")
                            continue

                        metadata = metadata_bytes.decode('utf-8')
                        filename, filesize = metadata.split('|')
                        filesize = int(filesize)
                        filename = os.path.basename(filename) # Sanitize filename for security

                        # Handle existing files by appending a counter
                        base_filename, extension = os.path.splitext(filename)
                        counter = 1
                        original_filepath = os.path.join(self.save_folder_path, filename)
                        filepath = original_filepath
                        while os.path.exists(filepath):
                            filepath = os.path.join(self.save_folder_path, f"{base_filename}_{counter}{extension}")
                            counter += 1
                        if original_filepath != filepath:
                            self.update_status(f"File '{filename}' already exists, saving as '{os.path.basename(filepath)}'")


                        with open(filepath, "wb") as f:
                            received_bytes = 0
                            while received_bytes < filesize:
                                bytes_read = conn.recv(BUFFER_SIZE)
                                if not bytes_read: break # Connection closed or error
                                f.write(bytes_read)
                                received_bytes += len(bytes_read)
                                progress = (received_bytes / filesize) * 100
                                self.update_status(f"Receiving {filename}: {progress:.1f}%")
                                self.update_progress(progress)
                        self.update_status(f"File {filename} saved.\nWaiting for next connection...")
                        self.update_progress(0)
                except socket.timeout:
                    continue # No incoming connection, check if server should still be running
                except Exception as e:
                    self.update_status(f"Error during file reception: {e}")
                    self.update_progress(0)
        except Exception as e:
            self.update_status(f"Critical server error: {e}")
        finally:
            self.is_server_running = False
            server_socket.close() # Ensure socket is closed
            self.set_receiver_ui_state(False)
            if not str(self.status_label.text).startswith("Critical server error"):
                self.update_status("Server stopped.")
            self.update_progress(0)

if __name__ == '__main__':
    banner = pyfiglet.figlet_format("made by satifiedx")
    print(banner)
    FileSharerApp().run()