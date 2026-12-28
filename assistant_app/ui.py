import json
import queue
import math
import threading
import tkinter as tk
from tkinter import messagebox, scrolledtext

from PIL import ImageTk

from .image_gallery import ImageGallery, download_thumbnail, open_external_url
from .math_format import format_math_text
from .mcp_host import MCPToolHost
from .ollama import check_ollama, stream_chat
from .settings import load_settings, save_settings
from .speech_input import recognize_speech
from .speech_output import speak_text


SYSTEM_PROMPT = (
    "Answer directly and concisely. Prefer a short, clear response unless "
    "the user asks for detail. Whenever answering with a formula or rational "
    "numeric value, use plain Unicode text only: never use LaTeX, dollar-sign "
    "math delimiters, or backslash commands. Use symbols such as ×, ·, ÷, √, "
    "≈, ≤, ≥, superscripts, and subscripts where appropriate. Use tools when "
    "the user asks for current weather or basic device information. Use the "
    "search_images tool whenever the user asks to search for or find pictures, "
    "images, or photos, and show its results inline in chat. Do not claim "
    "to generate images. Use the location and map tools for requested place "
    "searches and distance estimates. "
    "When the user asks for weather at their current location, use "
    "get_current_weather_at_current_location; do not guess their location. "
    "Current-location access is enabled at app startup and is read once when the "
    "app starts; use it again only when the user's request needs it. Windows "
    "Location services may still deny access; explain any resulting error."
)


def build_system_prompt(assistant_name):
    assistant_name = " ".join(assistant_name.split()) or "Assistant"
    return (
        f"{SYSTEM_PROMPT}\n"
        f"The assistant's configured name is {json.dumps(assistant_name, ensure_ascii=False)}. "
        "When asked your name, answer with this configured name."
    )


COLORS = {
    "background": "#10111a",
    "sidebar": "#171821",
    "panel": "#191a25",
    "input": "#22232f",
    "chat": "#14151f",
    "text": "#f4f3fb",
    "muted": "#aaa9b8",
    "accent": "#a98cff",
    "green": "#89d9b0",
    "border": "#30313e",
}
NAV_ITEMS = (
    ("chat", "▣", "Chat"),
    ("weather", "☀", "Weather"),
    ("maps", "⌖", "Maps"),
    ("images", "▧", "Images"),
    ("system", "ⓘ", "Device info"),
    ("tools", "⌘", "MCP tools"),
    ("settings", "⚙", "Settings"),
)


class DesktopAssistant:
    def __init__(self, root):
        self.root = root
        self.root.title("Local Assistant")
        self.root.geometry("1020x720")
        self.root.minsize(760, 540)
        self.root.configure(bg=COLORS["background"])
        self.events = queue.Queue()
        self.speech_jobs = queue.Queue()
        self.history = []
        self.tool_errors = []
        self.busy = False
        self.is_listening = False
        self.response_marked = False
        self.ai_thinking = False
        self.orb_phase = 0.0
        self.orb_animation_id = None
        self.cancelled = threading.Event()
        self.tool_definitions = []
        self.mcp_host = MCPToolHost()
        self.location_access_enabled = True
        self.mcp_host.set_location_access(self.location_access_enabled)
        self.location_loading = False
        self.pending_chat_image_payloads = []
        self.pending_chat_image_errors = []
        self.chat_image_generation = 0
        self.chat_image_labels = {}
        self.chat_image_photos = {}

        try:
            settings = load_settings()
        except RuntimeError as exc:
            messagebox.showerror("Settings", str(exc))
            settings = {
                "url": "http://localhost:11434",
                "model": "qwen3.5:4b",
                "assistant_name": "Assistant",
                "voice": False,
                "weather_location": "",
            }
        self.url_var = tk.StringVar(value=settings["url"])
        self.model_var = tk.StringVar(value=settings["model"])
        self.assistant_name_var = tk.StringVar(value=settings["assistant_name"])
        self.voice_var = tk.BooleanVar(value=settings["voice"])
        self.location_var = tk.StringVar(value=settings["weather_location"])
        self.map_destination_var = tk.StringVar()
        self.root.title(f"{self._assistant_name()} — Local Assistant")

        self._build_ui()
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.after(40, self._process_events)
        threading.Thread(target=self._start_mcp_host, daemon=True).start()
        threading.Thread(
            target=self._check_connection,
            args=(self.url_var.get().strip(), self.model_var.get().strip()),
            daemon=True,
        ).start()
        threading.Thread(target=self._speech_worker, daemon=True).start()

    def _build_ui(self):
        shell = tk.Frame(self.root, bg=COLORS["background"])
        shell.pack(fill="both", expand=True)
        self.sidebar = tk.Frame(shell, width=190, bg=COLORS["sidebar"])
        self.sidebar.pack(side="left", fill="y")
        self.sidebar.pack_propagate(False)
        self.brand_label = tk.Label(
            self.sidebar,
            text=f"◈  {self._assistant_name()}",
            bg=COLORS["sidebar"],
            fg=COLORS["text"],
            font=("Segoe UI", 14, "bold"),
            anchor="w",
            padx=17,
            pady=22,
        )
        self.brand_label.pack(fill="x")

        self.nav_buttons = {}
        for key, icon, label in NAV_ITEMS:
            button = tk.Button(
                self.sidebar,
                text=f"{icon}   {label}",
                command=lambda page=key: self.show_page(page),
                bg=COLORS["sidebar"],
                fg="#c8c6d4",
                activebackground="#292637",
                activeforeground=COLORS["text"],
                relief="flat",
                anchor="w",
                padx=17,
                pady=12,
                font=("Segoe UI Symbol", 10),
            )
            button.pack(fill="x", padx=8, pady=2)
            self.nav_buttons[key] = button

        tk.Label(
            self.sidebar,
            text="LOCAL MODEL  ·  MCP TOOLS",
            bg=COLORS["sidebar"],
            fg="#777888",
            font=("Segoe UI", 8, "bold"),
            anchor="w",
            padx=17,
        ).pack(side="bottom", fill="x", pady=18)

        content = tk.Frame(shell, bg=COLORS["background"])
        content.pack(side="left", fill="both", expand=True)
        header = tk.Frame(content, bg=COLORS["background"])
        header.pack(fill="x", padx=26, pady=(20, 14))
        self.page_title = tk.Label(
            header,
            text="Chat",
            bg=COLORS["background"],
            fg=COLORS["text"],
            font=("Segoe UI", 18, "bold"),
        )
        self.page_title.pack(side="left")
        self.status = tk.Label(
            header,
            text="Connecting...",
            bg=COLORS["background"],
            fg=COLORS["muted"],
            font=("Segoe UI", 9),
        )
        self.status.pack(side="right")
        self.ai_orb = tk.Canvas(
            header,
            width=58,
            height=58,
            bg=COLORS["background"],
            highlightthickness=0,
        )
        self.ai_orb.pack(side="right", padx=(12, 0))
        self._draw_ai_orb()

        self.pages = {}
        for key, _, _ in NAV_ITEMS:
            page = tk.Frame(content, bg=COLORS["background"])
            self.pages[key] = page
        self._build_chat_page(self.pages["chat"])
        self._build_weather_page(self.pages["weather"])
        self._build_maps_page(self.pages["maps"])
        self._build_images_page(self.pages["images"])
        self._build_system_page(self.pages["system"])
        self._build_tools_page(self.pages["tools"])
        self._build_settings_page(self.pages["settings"])
        self.show_page("chat")
        self.prompt.focus_set()

    def _build_chat_page(self, page):
        self.chat = scrolledtext.ScrolledText(
            page,
            height=6,
            wrap="word",
            state="disabled",
            bg=COLORS["chat"],
            fg="#e8e7ef",
            insertbackground="white",
            relief="flat",
            padx=18,
            pady=16,
            font=("Segoe UI", 11),
            spacing1=3,
            spacing3=11,
        )
        self.chat.tag_configure(
            "user_label", foreground="#c4aaff", font=("Segoe UI", 9, "bold")
        )
        self.chat.tag_configure(
            "assistant_label", foreground=COLORS["green"], font=("Segoe UI", 9, "bold")
        )
        self.chat.tag_configure(
            "message", foreground="#e8e7ef", lmargin1=8, lmargin2=8, spacing3=12
        )
        self.chat.tag_configure("notice", foreground="#ffbaba", font=("Segoe UI", 9))
        self._append_chat(
            f"Welcome to {self._assistant_name()}\n",
            "assistant_label",
        )
        self._append_chat(
            "Type a message below or use Voice to dictate. You can ask for current weather, "
            "including your current location, search for pictures, or ask for device "
            "information. Picture results appear in chat; the Images page also has search. "
            "Use the sound checkbox below to hear replies.\n\n",
            "message",
        )

        footer = tk.Frame(page, bg=COLORS["background"])
        footer.pack(fill="x", padx=26, pady=(0, 14))
        self.voice_button = tk.Button(
            footer,
            text="🎙 Voice",
            command=self.start_voice_input,
            bg="#26344c",
            fg="#b8dcff",
            activebackground="#344d70",
            activeforeground="white",
            relief="flat",
            padx=12,
            pady=10,
            font=("Segoe UI", 9, "bold"),
        )
        self.voice_button.pack(side="left", padx=(0, 9), anchor="s")
        self.prompt = tk.Text(
            footer,
            width=30,
            height=3,
            wrap="word",
            bg=COLORS["input"],
            fg=COLORS["text"],
            insertbackground="white",
            relief="flat",
            padx=12,
            pady=10,
            font=("Segoe UI", 11),
        )
        self.prompt.pack(side="left", fill="both", expand=True)
        self.prompt.bind("<Return>", self._on_enter)
        self.send_button = tk.Button(
            footer,
            text="Send",
            command=self.send_message,
            bg=COLORS["accent"],
            fg="#1b1527",
            activebackground="#c0aaff",
            relief="flat",
            padx=18,
            pady=10,
            font=("Segoe UI", 10, "bold"),
        )
        self.send_button.pack(side="left", padx=(10, 0), anchor="s")
        self.speak_replies_checkbox = tk.Checkbutton(
            page,
            text="🔊 Speak AI replies aloud",
            variable=self.voice_var,
            command=self._save_settings,
            bg=COLORS["background"],
            fg="#b8dcff",
            selectcolor=COLORS["input"],
            activebackground=COLORS["background"],
            activeforeground=COLORS["text"],
            font=("Segoe UI", 10),
        )
        self.speak_replies_checkbox.pack(anchor="w", padx=26, pady=(0, 5))
        tk.Label(
            page,
            text="Enter to send  ·  Shift+Enter for a new line  ·  Runs locally",
            bg=COLORS["background"],
            fg="#777888",
            font=("Segoe UI", 8),
        ).pack(pady=(0, 10))
        self.chat.pack(
            fill="both",
            expand=True,
            padx=26,
            pady=(0, 14),
            before=footer,
        )

    def _build_weather_page(self, page):
        card = self._card(page)
        tk.Label(
            card,
            text="Current weather",
            bg=COLORS["panel"],
            fg=COLORS["text"],
            font=("Segoe UI", 15, "bold"),
        ).pack(anchor="w")
        tk.Label(
            card,
            text="Look up current conditions from Open-Meteo. An internet connection is required.",
            bg=COLORS["panel"],
            fg=COLORS["muted"],
            font=("Segoe UI", 10),
        ).pack(anchor="w", pady=(6, 18))
        row = tk.Frame(card, bg=COLORS["panel"])
        row.pack(fill="x")
        self._entry(row, self.location_var).pack(
            side="left", fill="x", expand=True, padx=(0, 10)
        )
        self._button(row, "Get weather", self.get_weather).pack(side="left")
        self.weather_result = tk.Label(
            card,
            text="Enter a city to check its current weather.",
            bg=COLORS["panel"],
            fg="#e8e7ef",
            font=("Segoe UI", 12),
            justify="left",
            anchor="nw",
            wraplength=680,
        )
        self.weather_result.pack(fill="x", anchor="w", pady=(24, 0))

    def _build_maps_page(self, page):
        card = self._card(page)
        tk.Label(
            card,
            text="Location and distances",
            bg=COLORS["panel"],
            fg=COLORS["text"],
            font=("Segoe UI", 15, "bold"),
        ).pack(anchor="w")
        self.maps_description = tk.Label(
            card,
            text=(
                "Search places or estimate straight-line distances using OpenStreetMap. "
                "Route distances for driving or walking are not provided."
            ),
            bg=COLORS["panel"],
            fg=COLORS["muted"],
            font=("Segoe UI", 10),
            justify="left",
            wraplength=700,
        )
        self.maps_description.pack(anchor="w", pady=(6, 15))
        self.location_access_notice = tk.Label(
            card,
            text=(
                "Current location is looked up automatically once when the app starts "
                "and can be refreshed here. Coordinates may be sent to OpenStreetMap "
                "for place names or Open-Meteo for local weather. Windows Location "
                "services must allow desktop apps."
            ),
            bg=COLORS["panel"],
            fg=COLORS["muted"],
            font=("Segoe UI", 10),
            justify="left",
            wraplength=700,
        )
        self.location_access_notice.pack(anchor="w", pady=(0, 12))
        self._button(card, "Refresh current location", self.get_my_location).pack(
            anchor="w"
        )
        self.location_result = tk.Label(
            card,
            text="Current location will be looked up when startup finishes.",
            bg=COLORS["panel"],
            fg="#e8e7ef",
            font=("Segoe UI", 10),
            justify="left",
            anchor="nw",
            wraplength=700,
        )
        self.location_result.pack(fill="x", anchor="w", pady=(10, 18))
        tk.Label(
            card,
            text="Measure distance from your current location to",
            bg=COLORS["panel"],
            fg=COLORS["muted"],
            font=("Segoe UI", 10),
        ).pack(anchor="w", pady=(0, 7))
        row = tk.Frame(card, bg=COLORS["panel"])
        row.pack(fill="x")
        self._entry(row, self.map_destination_var).pack(
            side="left", fill="x", expand=True, padx=(0, 10)
        )
        self._button(row, "Measure", self.measure_current_distance).pack(side="left")
        self.distance_result = tk.Label(
            card,
            text="Distance results are estimates in a straight line.",
            bg=COLORS["panel"],
            fg="#e8e7ef",
            font=("Segoe UI", 10),
            justify="left",
            anchor="nw",
            wraplength=700,
        )
        self.distance_result.pack(fill="x", anchor="w", pady=(12, 0))
        card.bind("<Configure>", self._resize_maps_page, add="+")

    def _build_images_page(self, page):
        self.image_gallery = ImageGallery(
            page,
            COLORS,
            self.events,
            self.search_images,
        )
        self.image_gallery.pack(fill="both", expand=True)

    def _resize_maps_page(self, event):
        wraplength = max(260, event.width - 56)
        self.maps_description.configure(wraplength=wraplength)
        self.location_access_notice.configure(wraplength=wraplength)
        self.location_result.configure(wraplength=wraplength)
        self.distance_result.configure(wraplength=wraplength)

    def _build_system_page(self, page):
        card = self._card(page)
        tk.Label(
            card,
            text="Basic device information",
            bg=COLORS["panel"],
            fg=COLORS["text"],
            font=("Segoe UI", 15, "bold"),
        ).pack(anchor="w")
        tk.Label(
            card,
            text="Read-only OS, CPU, memory, drive, and battery details. "
            "No files, running processes, usernames, or network identifiers are accessed.",
            bg=COLORS["panel"],
            fg=COLORS["muted"],
            font=("Segoe UI", 10),
            justify="left",
            wraplength=700,
        ).pack(anchor="w", pady=(6, 18))
        self._button(card, "Refresh device info", self.get_system_info).pack(anchor="w")
        self.system_result = tk.Label(
            card,
            text="Device information has not been loaded.",
            bg=COLORS["panel"],
            fg="#e8e7ef",
            font=("Consolas", 11),
            justify="left",
            anchor="nw",
        )
        self.system_result.pack(fill="x", anchor="w", pady=(20, 0))
        card.bind("<Configure>", self._resize_system_info, add="+")

    def _resize_system_info(self, event):
        self.system_result.configure(wraplength=max(260, event.width - 56))

    def _build_tools_page(self, page):
        card = self._card(page)
        tk.Label(
            card,
            text="Bundled MCP tools",
            bg=COLORS["panel"],
            fg=COLORS["text"],
            font=("Segoe UI", 15, "bold"),
        ).pack(anchor="w")
        tk.Label(
            card,
            text="The desktop app hosts a local MCP server over stdio. These read-only tools are shared with chat.",
            bg=COLORS["panel"],
            fg=COLORS["muted"],
            font=("Segoe UI", 10),
            wraplength=700,
            justify="left",
        ).pack(anchor="w", pady=(6, 18))
        self.tools_result = tk.Label(
            card,
            text="Connecting to the bundled MCP server...",
            bg=COLORS["panel"],
            fg="#e8e7ef",
            font=("Segoe UI", 11),
            justify="left",
            anchor="nw",
        )
        self.tools_result.pack(fill="x", anchor="w")

    def _build_settings_page(self, page):
        card = self._card(page)
        tk.Label(
            card,
            text="Assistant identity",
            bg=COLORS["panel"],
            fg=COLORS["text"],
            font=("Segoe UI", 15, "bold"),
        ).pack(anchor="w")
        tk.Label(
            card,
            text="The assistant will use this name when you ask who it is.",
            bg=COLORS["panel"],
            fg=COLORS["muted"],
            font=("Segoe UI", 10),
        ).pack(anchor="w", pady=(6, 10))
        tk.Label(
            card,
            text="Assistant name",
            bg=COLORS["panel"],
            fg=COLORS["muted"],
        ).pack(anchor="w", pady=(0, 5))
        self._entry(card, self.assistant_name_var).pack(fill="x")
        self._button(card, "Save assistant name", self.save_assistant_name).pack(
            anchor="w",
            pady=(10, 22),
        )
        tk.Label(
            card,
            text="Ollama connection",
            bg=COLORS["panel"],
            fg=COLORS["text"],
            font=("Segoe UI", 15, "bold"),
        ).pack(anchor="w")
        tk.Label(card, text="Ollama address", bg=COLORS["panel"], fg=COLORS["muted"]).pack(
            anchor="w", pady=(18, 5)
        )
        self._entry(card, self.url_var).pack(fill="x")
        tk.Label(card, text="Model name", bg=COLORS["panel"], fg=COLORS["muted"]).pack(
            anchor="w", pady=(14, 5)
        )
        self._entry(card, self.model_var).pack(fill="x")
        self._button(card, "Save and check connection", self.check_connection).pack(anchor="w", pady=(18, 0))

    def _card(self, page):
        card = tk.Frame(
            page,
            bg=COLORS["panel"],
            highlightthickness=1,
            highlightbackground=COLORS["border"],
            padx=22,
            pady=22,
        )
        card.pack(fill="x", padx=26, pady=(0, 18))
        return card

    @staticmethod
    def _entry(parent, variable):
        return tk.Entry(
            parent,
            textvariable=variable,
            bg=COLORS["input"],
            fg=COLORS["text"],
            insertbackground="white",
            relief="flat",
            font=("Segoe UI", 11),
        )

    @staticmethod
    def _button(parent, text, command):
        return tk.Button(
            parent,
            text=text,
            command=command,
            bg="#343044",
            fg="#e5dcff",
            activebackground="#49405f",
            activeforeground="white",
            relief="flat",
            padx=15,
            pady=9,
            font=("Segoe UI", 10, "bold"),
        )

    def show_page(self, page_name):
        for page in self.pages.values():
            page.pack_forget()
        self.pages[page_name].pack(fill="both", expand=True)
        titles = dict((key, label) for key, _, label in NAV_ITEMS)
        self.page_title.configure(text=titles[page_name])
        for key, button in self.nav_buttons.items():
            button.configure(
                bg="#292637" if key == page_name else COLORS["sidebar"],
                fg=COLORS["text"] if key == page_name else "#c8c6d4",
            )
        if page_name == "system" and not self.system_result.cget("text").startswith("Operating system:"):
            self.get_system_info()

    def _on_enter(self, event):
        if event.state & 0x0001:
            return None
        self.send_message()
        return "break"

    def _draw_ai_orb(self):
        self.ai_orb.delete("all")
        center = 29
        pulse = math.sin(self.orb_phase) if self.ai_thinking else 0
        scale = 0.94 + 0.06 * pulse if self.ai_thinking else 0.92
        layers = (
            (26, "#102141", "#286eb3"),
            (21, "#123765", "#347fc7"),
            (16, "#185b9b", "#64aff4"),
            (11, "#2c8fdb", "#a1d9ff"),
            (6, "#9bdcff", "#d8f4ff"),
            (2.5, "#f3fcff", "#ffffff"),
        )
        for radius, color, outline in layers:
            radius *= scale
            self.ai_orb.create_oval(
                center - radius,
                center - radius,
                center + radius,
                center + radius,
                fill=color,
                outline=outline if self.ai_thinking else color,
                width=2 if self.ai_thinking else 1,
            )
        if self.ai_thinking:
            glow_radius = 27 + 1.5 * pulse
            self.ai_orb.create_oval(
                center - glow_radius,
                center - glow_radius,
                center + glow_radius,
                center + glow_radius,
                outline="#55aaff",
                width=1,
            )

    def _set_ai_thinking(self, active):
        self.ai_thinking = active
        if active:
            if self.orb_animation_id is None:
                self._animate_ai_orb()
        else:
            if self.orb_animation_id is not None:
                self.root.after_cancel(self.orb_animation_id)
                self.orb_animation_id = None
            self._draw_ai_orb()

    def _animate_ai_orb(self):
        self.orb_animation_id = None
        if not self.ai_thinking:
            return
        self.orb_phase += 0.22
        self._draw_ai_orb()
        self.orb_animation_id = self.root.after(55, self._animate_ai_orb)

    def start_voice_input(self):
        if self.busy or self.is_listening:
            return
        self.is_listening = True
        self.voice_button.configure(text="🎙 Listening...", state="disabled")
        self.send_button.configure(state="disabled")
        self.status.configure(text="Listening... speak now")
        threading.Thread(target=self._listen_for_speech, daemon=True).start()

    def _listen_for_speech(self):
        try:
            transcript = recognize_speech(
                status_callback=lambda text: self.events.put(("speech_status", text))
            )
            self.events.put(("speech_result", transcript))
        except Exception as exc:
            self.events.put(("speech_error", str(exc)))

    def _append_chat(self, text, tag=None):
        self.chat.configure(state="normal")
        self.chat.insert("end", text, tag)
        self.chat.configure(state="disabled")
        self.chat.see("end")

    def _show_error(self, text):
        self._append_chat(text + "\n\n", "notice")

    def _save_settings(self):
        try:
            assistant_name = self._assistant_name()
            save_settings(
                self.url_var.get().strip(),
                self.model_var.get().strip(),
                self.voice_var.get(),
                self.location_var.get().strip(),
                assistant_name,
            )
        except RuntimeError as exc:
            messagebox.showerror("Settings", str(exc))
            return False
        self.assistant_name_var.set(assistant_name)
        self.root.title(f"{assistant_name} — Local Assistant")
        self.brand_label.configure(text=f"◈  {assistant_name}")
        return True

    def _assistant_name(self):
        return " ".join(self.assistant_name_var.get().split()) or "Assistant"

    def save_assistant_name(self):
        if self._save_settings():
            self.status.configure(text=f"Assistant name saved · {self._assistant_name()}")

    def _start_mcp_host(self):
        try:
            self.mcp_host.start()
            self.events.put(("mcp_ready", self.mcp_host.ollama_tools()))
        except Exception as exc:
            self.events.put(("mcp_error", str(exc)))

    def _check_connection(self, url, model):
        try:
            exists, models = check_ollama(url, model)
            self.events.put(("connection", (exists, models)))
        except Exception as exc:
            self.events.put(("connection_error", str(exc)))

    def check_connection(self):
        url = self.url_var.get().strip()
        model = self.model_var.get().strip()
        if not url or not model:
            messagebox.showerror("Ollama settings", "Enter an address and model name.")
            return
        self._save_settings()
        self.status.configure(text="Checking Ollama...")
        threading.Thread(
            target=self._check_connection,
            args=(url, model),
            daemon=True,
        ).start()

    def send_message(self):
        if self.busy or self.is_listening:
            return
        text = self.prompt.get("1.0", "end-1c").strip()
        url = self.url_var.get().strip().rstrip("/")
        model = self.model_var.get().strip()
        if not text:
            return
        if not url or not model:
            self.show_page("settings")
            messagebox.showerror("Ollama settings", "Enter an address and model name.")
            return

        self._save_settings()
        self.tool_errors.clear()
        self.pending_chat_image_payloads.clear()
        self.pending_chat_image_errors.clear()
        self._append_chat("You\n", "user_label")
        self._append_chat(text + "\n\n", "message")
        self.prompt.delete("1.0", "end")
        self.history.append({"role": "user", "content": text})
        self.busy = True
        self.cancelled.clear()
        self.status.configure(text=f"Thinking with {model}...")
        self.send_button.configure(state="disabled")
        self.voice_button.configure(state="disabled")
        self._set_ai_thinking(True)
        self._append_chat(f"{self._assistant_name()}\n", "assistant_label")
        self.chat.mark_set("assistant_response", "end-1c")
        self.chat.mark_gravity("assistant_response", "left")
        self.response_marked = True
        location_state = (
            "The app looks up current location automatically at startup. Use "
            "location tools again only when needed for the user's current request."
        )
        messages = [
            {
                "role": "system",
                "content": f"{build_system_prompt(self._assistant_name())} {location_state}",
            }
        ] + self.history[-12:]
        threading.Thread(
            target=self._run_chat,
            args=(url, model, messages, list(self.tool_definitions)),
            daemon=True,
        ).start()

    def _run_chat(self, url, model, messages, tools):
        try:
            answer = stream_chat(
                url,
                model,
                messages,
                self.events,
                self.cancelled,
                tools=tools,
                tool_host=self.mcp_host,
            )
            self.events.put(("complete", answer))
        except Exception as exc:
            self.events.put(("chat_error", str(exc)))

    def _call_feature(self, tool_name, arguments, event_name):
        try:
            result = self.mcp_host.call_tool(tool_name, arguments)
            self.events.put((event_name, result))
        except Exception as exc:
            self.events.put(("feature_error", (event_name, str(exc))))

    def get_weather(self):
        location = self.location_var.get().strip()
        if not location:
            messagebox.showinfo("Weather", "Enter a city or location first.")
            return
        self._save_settings()
        self.weather_result.configure(text="Getting current weather...")
        threading.Thread(
            target=self._call_feature,
            args=("get_current_weather", {"location": location}, "weather_result"),
            daemon=True,
        ).start()

    def get_system_info(self):
        self.system_result.configure(text="Reading basic device information...")
        threading.Thread(
            target=self._call_feature,
            args=("get_system_info", {}, "system_result"),
            daemon=True,
        ).start()

    def get_my_location(self):
        if self.location_loading:
            return
        self.location_loading = True
        self.location_result.configure(text="Requesting a location fix from Windows...")
        threading.Thread(
            target=self._call_feature,
            args=("get_current_location", {}, "location_result"),
            daemon=True,
        ).start()

    def measure_current_distance(self):
        destination = self.map_destination_var.get().strip()
        if not destination:
            self.distance_result.configure(text="Enter a destination first.")
            return
        self.distance_result.configure(text="Finding the destination and measuring...")
        threading.Thread(
            target=self._call_feature,
            args=(
                "measure_distance_from_current_location",
                {"destination": destination},
                "distance_result",
            ),
            daemon=True,
        ).start()

    def search_images(self):
        query = self.image_gallery.query_var.get().strip()
        if not query:
            self.image_gallery.show_error("Enter a subject to search for images.")
            return
        self.image_gallery.set_searching(query)
        threading.Thread(
            target=self._call_feature,
            args=("search_images", {"query": query}, "gallery_search_results"),
            daemon=True,
        ).start()

    def _append_chat_widget(self, widget):
        self.chat.configure(state="normal")
        self.chat.window_create(
            "end",
            window=widget,
            align="center",
            padx=8,
            pady=5,
        )
        self.chat.insert("end", "\n")
        self.chat.configure(state="disabled")
        self.chat.see("end")

    def _show_pending_chat_images(self):
        for payload in self.pending_chat_image_payloads:
            self._append_chat_image_results(payload)
        for detail in self.pending_chat_image_errors:
            self._show_error(f"Image search failed: {detail}")
        self.pending_chat_image_payloads.clear()
        self.pending_chat_image_errors.clear()

    def _append_chat_image_results(self, payload):
        try:
            data = json.loads(payload)
        except (TypeError, json.JSONDecodeError):
            self._show_error("Image search returned invalid results.")
            return
        results = data.get("results") if isinstance(data, dict) else None
        if not isinstance(results, list):
            self._show_error("Image search returned an unexpected result format.")
            return
        query = data.get("query", "your search")
        source = data.get("source", "Image search")
        self._append_chat(
            f"\nImage results for “{query}” · {source}\n",
            "assistant_label",
        )
        if not results:
            self._append_chat("No matching images were found.\n", "message")
            return

        for index, result in enumerate(results):
            if not isinstance(result, dict):
                continue
            self.chat_image_generation += 1
            generation = self.chat_image_generation
            result_index = index
            image_url = result.get("image_url", "")
            page_url = result.get("page_url", "")
            self._append_chat(
                f"\n{index + 1}. {result.get('title') or 'Untitled image'}\n",
                "assistant_label",
            )
            preview = tk.Label(
                self.chat,
                text="Loading preview…",
                bg=COLORS["input"],
                fg=COLORS["muted"],
                font=("Segoe UI", 9),
                width=36,
                height=10,
                cursor="hand2",
            )
            preview.bind(
                "<Button-1>",
                lambda _event, url=image_url: open_external_url(url),
            )
            self.chat_image_labels[(generation, result_index)] = preview
            self._append_chat_widget(preview)
            self._append_chat(
                f"License: {result.get('license') or 'See source page'}\n"
                f"Attribution: {result.get('attribution') or 'See source page'}\n",
                "message",
            )
            actions = tk.Frame(self.chat, bg=COLORS["chat"])
            for label, url in (
                ("Open image", image_url),
                ("Source & attribution", page_url),
            ):
                tk.Button(
                    actions,
                    text=label,
                    command=lambda target=url: open_external_url(target),
                    bg="#343044",
                    fg="#e5dcff",
                    activebackground="#49405f",
                    activeforeground="white",
                    relief="flat",
                    padx=9,
                    pady=5,
                    font=("Segoe UI", 8, "bold"),
                ).pack(side="left", padx=(0, 8))
            self._append_chat_widget(actions)
            threading.Thread(
                target=self._load_chat_thumbnail,
                args=(
                    generation,
                    result_index,
                    result.get("thumbnail_url", ""),
                ),
                daemon=True,
            ).start()

    def _load_chat_thumbnail(self, generation, index, url):
        try:
            image = download_thumbnail(url)
        except Exception as exc:
            self.events.put(("chat_image_thumbnail", (generation, index, None, str(exc))))
        else:
            self.events.put(("chat_image_thumbnail", (generation, index, image, None)))

    def _handle_chat_image_thumbnail(self, generation, index, image, error):
        label = self.chat_image_labels.get((generation, index))
        if label is None:
            return
        if error:
            label.configure(text="Preview unavailable", image="")
            self.chat_image_labels.pop((generation, index), None)
            return
        photo = ImageTk.PhotoImage(image)
        self.chat_image_photos[(generation, index)] = photo
        label.configure(image=photo, text="", width=0, height=0)
        self.chat_image_labels.pop((generation, index), None)

    def _process_events(self):
        try:
            while True:
                event, value = self.events.get_nowait()
                if event == "speech_status":
                    self.status.configure(text=value)
                elif event == "speech_result":
                    self.is_listening = False
                    self.voice_button.configure(text="🎙 Voice", state="normal")
                    if not self.busy:
                        self.send_button.configure(state="normal")
                    current_text = self.prompt.get("1.0", "end-1c").strip()
                    if current_text:
                        self.prompt.insert("end", " ")
                    self.prompt.insert("end", value)
                    self.prompt.focus_set()
                    self.status.configure(text="Speech recognized · review and send")
                elif event == "speech_error":
                    self.is_listening = False
                    self.voice_button.configure(text="🎙 Voice", state="normal")
                    if not self.busy:
                        self.send_button.configure(state="normal")
                    self.status.configure(text="Speech recognition unavailable")
                    self._show_error(f"Speech recognition failed: {value}")
                elif event == "token":
                    self._append_chat(value)
                elif event == "clear_stream":
                    if self.response_marked:
                        self.chat.configure(state="normal")
                        self.chat.delete("assistant_response", "end-1c")
                        self.chat.configure(state="disabled")
                elif event == "gpu_retry":
                    self.status.configure(text="GPU unavailable; retrying on CPU...")
                elif event == "tool_status":
                    self.status.configure(text=f"Using MCP tool: {value}")
                elif event == "tool_error":
                    self.tool_errors.append(value)
                elif event == "image_search_results":
                    self.pending_chat_image_payloads.append(value)
                elif event == "image_search_error":
                    self.pending_chat_image_errors.append(value)
                elif event == "gallery_search_results":
                    self.image_gallery.show_results(value)
                elif event == "image_thumbnail":
                    self.image_gallery.handle_thumbnail(*value)
                elif event == "chat_image_thumbnail":
                    self._handle_chat_image_thumbnail(*value)
                elif event == "complete":
                    self._set_ai_thinking(False)
                    answer = format_math_text(value)
                    if self.response_marked:
                        self.chat.configure(state="normal")
                        self.chat.delete("assistant_response", "end-1c")
                        self.chat.insert("end", answer, "message")
                        self.chat.configure(state="disabled")
                        self.chat.see("end")
                        self.response_marked = False
                    if answer:
                        self.history.append({"role": "assistant", "content": answer})
                        if self.voice_var.get():
                            self.speech_jobs.put(answer)
                    for error in self.tool_errors:
                        self._append_chat(f"\nMCP tool failed: {error}", "notice")
                    self.tool_errors.clear()
                    self.busy = False
                    self.send_button.configure(state="normal")
                    self.voice_button.configure(state="normal")
                    self.status.configure(text=f"Ready · {self.model_var.get().strip()}")
                    self._show_pending_chat_images()
                    self._append_chat("\n\n")
                elif event == "chat_error":
                    self._set_ai_thinking(False)
                    self.busy = False
                    self.send_button.configure(state="normal")
                    self.voice_button.configure(state="normal")
                    self.status.configure(text="Ollama error")
                    for error in self.tool_errors:
                        self._show_error(f"MCP tool failed: {error}")
                    self.tool_errors.clear()
                    self._show_error(f"Couldn't get a response: {value}")
                    self._show_pending_chat_images()
                elif event == "connection":
                    exists, models = value
                    if exists:
                        self.status.configure(text=f"Ready · {self.model_var.get().strip()}")
                    else:
                        available = ", ".join(models) if models else "none installed"
                        self.status.configure(text="Model not found")
                        self._show_error(
                            f"Model '{self.model_var.get().strip()}' is not installed. "
                            f"Available models: {available}."
                        )
                elif event == "connection_error":
                    self.status.configure(text="Ollama not reachable")
                    self._show_error(f"Couldn't connect to Ollama: {value}")
                elif event == "mcp_ready":
                    self.tool_definitions = value
                    self.tools_result.configure(text=self._format_tool_list(value))
                    self.status.configure(text="MCP tools connected")
                    self.get_my_location()
                elif event == "mcp_error":
                    self.tools_result.configure(text=f"MCP tools unavailable: {value}")
                    self.location_result.configure(
                        text=f"Current location lookup could not start: {value}"
                    )
                    self.status.configure(text="MCP tools unavailable")
                elif event == "weather_result":
                    self.weather_result.configure(text=value)
                elif event == "location_result":
                    self.location_loading = False
                    self.location_result.configure(text=value)
                elif event == "distance_result":
                    self.distance_result.configure(text=value)
                elif event == "system_result":
                    self.system_result.configure(text=value)
                elif event == "feature_error":
                    target, detail = value
                    if target == "weather_result":
                        self.weather_result.configure(text=f"Weather lookup failed: {detail}")
                    elif target == "location_result":
                        self.location_loading = False
                        self.location_result.configure(text=f"Location unavailable: {detail}")
                    elif target == "distance_result":
                        self.distance_result.configure(text=f"Distance unavailable: {detail}")
                    elif target == "gallery_search_results":
                        self.image_gallery.show_error(detail)
                    elif target == "image_search_results":
                        self.pending_chat_image_errors.append(detail)
                    else:
                        self.system_result.configure(text=f"Device information unavailable: {detail}")
                elif event == "voice_error":
                    self._show_error(f"Speech output is unavailable: {value}")
        except queue.Empty:
            pass
        self.root.after(40, self._process_events)

    @staticmethod
    def _format_tool_list(tools):
        if not tools:
            return "No MCP tools are available."
        return "\n\n".join(
            f"{tool['function']['name']}\n{tool['function']['description']}"
            for tool in tools
        )

    def _speech_worker(self):
        while True:
            text = self.speech_jobs.get()
            if text is None:
                return
            try:
                speak_text(text)
            except Exception as exc:
                self.events.put(("voice_error", str(exc)))

    def close(self):
        self.cancelled.set()
        self._set_ai_thinking(False)
        self.speech_jobs.put(None)
        self._save_settings()
        try:
            self.mcp_host.close()
        except Exception as exc:
            messagebox.showerror("MCP tools", f"Could not stop the MCP host cleanly: {exc}")
        self.root.destroy()
