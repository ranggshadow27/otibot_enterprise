# main.py
import customtkinter as ctk
from ui.app import OtibotApp

if __name__ == "__main__":
    root = ctk.CTk()
    app = OtibotApp(root)
    root.mainloop()