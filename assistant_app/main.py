import tkinter as tk

from .ui import DesktopAssistant


def main():
    root = tk.Tk()
    DesktopAssistant(root)
    root.mainloop()
