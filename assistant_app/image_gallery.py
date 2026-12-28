import io
import json
import threading
import tkinter as tk
import urllib.error
import urllib.parse
import urllib.request
import webbrowser

from PIL import Image, ImageTk


THUMBNAIL_SIZE = (340, 220)
MAX_THUMBNAIL_BYTES = 8_000_000


def download_thumbnail(url):
    parsed = urllib.parse.urlsplit(url)
    hostname = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or not (
        hostname == "api.openverse.org"
        or hostname == "wikimedia.org"
        or hostname.endswith(".wikimedia.org")
    ):
        raise ValueError("Image preview URL is not from a supported image provider.")
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "LocalAssistant/1.0 (desktop image search)"},
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            content = response.read(MAX_THUMBNAIL_BYTES + 1)
    except urllib.error.URLError as exc:
        raise RuntimeError("Couldn't download this preview. Check your connection.") from exc
    if len(content) > MAX_THUMBNAIL_BYTES:
        raise ValueError("Image preview is larger than the allowed download size.")
    try:
        with Image.open(io.BytesIO(content)) as source:
            if source.width > 6000 or source.height > 6000:
                raise ValueError("Image preview dimensions are too large.")
            preview = source.convert("RGB")
            preview.thumbnail(THUMBNAIL_SIZE)
            return preview.copy()
    except (OSError, Image.DecompressionBombError) as exc:
        raise ValueError("The image provider returned an unreadable preview.") from exc


def open_external_url(url):
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme == "https" and parsed.hostname and not parsed.username:
        webbrowser.open(url)


class ImageGallery(tk.Frame):
    """Interactive, attributed image search results for the desktop UI."""

    def __init__(self, master, colors, events, search_callback):
        super().__init__(master, bg=colors["background"])
        self.colors = colors
        self.events = events
        self.search_callback = search_callback
        self.query_var = tk.StringVar()
        self.generation = 0
        self.cards = []
        self.preview_labels = {}
        self.photos = {}
        self.status_var = tk.StringVar(value="Search Openverse or Wikimedia Commons.")
        self._build()

    def _build(self):
        colors = self.colors
        card = tk.Frame(
            self,
            bg=colors["panel"],
            highlightthickness=1,
            highlightbackground=colors["border"],
            padx=20,
            pady=18,
        )
        card.pack(fill="x", padx=26, pady=(0, 12))
        tk.Label(
            card,
            text="Online image search",
            bg=colors["panel"],
            fg=colors["text"],
            font=("Segoe UI", 15, "bold"),
        ).pack(anchor="w")
        tk.Label(
            card,
            text=(
                "Search Openverse, with Wikimedia Commons as a fallback. Search terms "
                "are sent to the provider used. Results include license and attribution."
            ),
            bg=colors["panel"],
            fg=colors["muted"],
            font=("Segoe UI", 10),
            justify="left",
            wraplength=720,
        ).pack(anchor="w", pady=(6, 14))
        row = tk.Frame(card, bg=colors["panel"])
        row.pack(fill="x")
        self.query_entry = tk.Entry(
            row,
            textvariable=self.query_var,
            bg=colors["input"],
            fg=colors["text"],
            insertbackground="white",
            relief="flat",
            font=("Segoe UI", 11),
        )
        self.query_entry.pack(side="left", fill="x", expand=True, padx=(0, 10), ipady=8)
        self.query_entry.bind("<Return>", self._on_enter)
        tk.Button(
            row,
            text="Search images",
            command=self.search_callback,
            bg="#343044",
            fg="#e5dcff",
            activebackground="#49405f",
            activeforeground="white",
            relief="flat",
            padx=15,
            pady=9,
            font=("Segoe UI", 10, "bold"),
        ).pack(side="left")
        tk.Label(
            self,
            textvariable=self.status_var,
            bg=colors["background"],
            fg=colors["muted"],
            font=("Segoe UI", 9),
            anchor="w",
        ).pack(fill="x", padx=28, pady=(0, 8))

        gallery = tk.Frame(self, bg=colors["background"])
        gallery.pack(fill="both", expand=True, padx=26, pady=(0, 16))
        self.canvas = tk.Canvas(
            gallery,
            bg=colors["background"],
            highlightthickness=0,
        )
        scrollbar = tk.Scrollbar(gallery, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.results_frame = tk.Frame(self.canvas, bg=colors["background"])
        self.canvas_window = self.canvas.create_window(
            (0, 0),
            window=self.results_frame,
            anchor="nw",
        )
        self.results_frame.bind("<Configure>", self._update_scrollregion)
        self.canvas.bind("<Configure>", self._resize_results)

    def _on_enter(self, event):
        self.search_callback()
        return "break"

    def set_searching(self, query):
        self.generation += 1
        self._clear_cards()
        self.status_var.set(f"Searching Openverse and Wikimedia Commons for “{query}”…")

    def show_error(self, detail):
        self._clear_cards()
        self.status_var.set(f"Image search failed: {detail}")

    def show_results(self, payload):
        self.generation += 1
        generation = self.generation
        self._clear_cards()
        try:
            data = json.loads(payload)
        except (TypeError, ValueError):
            self.status_var.set("Image search returned invalid results.")
            return
        results = data.get("results") if isinstance(data, dict) else None
        if not isinstance(results, list):
            self.status_var.set("Image search returned an unexpected result format.")
            return
        query = data.get("query", "your search")
        self.query_var.set(query)
        if not results:
            self.status_var.set(f"No matching images found for “{query}”.")
            return
        source = data.get("source", "Image search")
        self.status_var.set(
            f"{len(results)} image result(s) for “{query}” · {source}"
        )
        for index, result in enumerate(results):
            if not isinstance(result, dict):
                continue
            self._add_card(index, result)
            thumbnail_url = result.get("thumbnail_url")
            if thumbnail_url:
                threading.Thread(
                    target=self._download_for_card,
                    args=(generation, index, thumbnail_url),
                    daemon=True,
                ).start()
        self._layout_cards()

    def handle_thumbnail(self, generation, index, image=None, error=None):
        if generation != self.generation or index not in self.preview_labels:
            return
        label = self.preview_labels[index]
        if error:
            label.configure(text="Preview unavailable", image="")
            return
        photo = ImageTk.PhotoImage(image)
        self.photos[index] = photo
        label.configure(image=photo, text="", cursor="hand2")
        label.bind(
            "<Button-1>",
            lambda _event, url=self._image_urls[index]: self._open_url(url),
        )

    def _download_for_card(self, generation, index, url):
        try:
            image = download_thumbnail(url)
        except Exception as exc:
            self.events.put(
                ("image_thumbnail", (generation, index, None, str(exc)))
            )
        else:
            self.events.put(("image_thumbnail", (generation, index, image, None)))

    def _add_card(self, index, result):
        colors = self.colors
        card = tk.Frame(
            self.results_frame,
            bg=colors["panel"],
            highlightthickness=1,
            highlightbackground=colors["border"],
            padx=12,
            pady=12,
        )
        self.cards.append(card)
        title = str(result.get("title") or "Untitled image")
        tk.Label(
            card,
            text=title,
            bg=colors["panel"],
            fg=colors["text"],
            font=("Segoe UI", 10, "bold"),
            justify="left",
            anchor="w",
            wraplength=340,
        ).pack(fill="x", pady=(0, 8))
        preview = tk.Label(
            card,
            text="Loading preview…",
            bg=colors["input"],
            fg=colors["muted"],
            font=("Segoe UI", 9),
            width=36,
            height=12,
        )
        preview.pack(fill="x")
        self.preview_labels[index] = preview
        self._image_urls[index] = result.get("image_url", "")
        metadata = (
            f"License: {result.get('license') or 'See source page'}\n"
            f"Attribution: {result.get('attribution') or 'See source page'}"
        )
        tk.Label(
            card,
            text=metadata,
            bg=colors["panel"],
            fg=colors["muted"],
            font=("Segoe UI", 8),
            justify="left",
            anchor="w",
            wraplength=340,
        ).pack(fill="x", pady=(8, 10))
        buttons = tk.Frame(card, bg=colors["panel"])
        buttons.pack(fill="x")
        self._link_button(
            buttons,
            "Open image",
            result.get("image_url", ""),
        ).pack(side="left")
        self._link_button(
            buttons,
            "Source & attribution",
            result.get("page_url", ""),
        ).pack(side="left", padx=(8, 0))

    def _link_button(self, parent, text, url):
        return tk.Button(
            parent,
            text=text,
            command=lambda: self._open_url(url),
            bg="#343044",
            fg="#e5dcff",
            activebackground="#49405f",
            activeforeground="white",
            relief="flat",
            padx=9,
            pady=6,
            font=("Segoe UI", 8, "bold"),
        )

    @staticmethod
    def _open_url(url):
        open_external_url(url)

    def _clear_cards(self):
        for card in self.cards:
            card.destroy()
        self.cards.clear()
        self.preview_labels.clear()
        self.photos.clear()
        self._image_urls = {}
        self.canvas.yview_moveto(0)

    def _layout_cards(self):
        columns = max(1, min(3, self.canvas.winfo_width() // 390))
        for column in range(columns):
            self.results_frame.grid_columnconfigure(column, weight=1)
        for index, card in enumerate(self.cards):
            card.grid(
                row=index // columns,
                column=index % columns,
                sticky="nsew",
                padx=6,
                pady=6,
            )

    def _resize_results(self, event):
        self.canvas.itemconfigure(self.canvas_window, width=event.width)
        self._layout_cards()

    def _update_scrollregion(self, _event):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))
