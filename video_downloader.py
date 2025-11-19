import customtkinter as ctk
import tkinter as tk
from tkinter import filedialog, messagebox
import threading
import queue
import os
import sys
import subprocess
from pathlib import Path
import requests
from io import BytesIO
from PIL import Image
import yt_dlp

# --- Configuration ---
ctk.set_appearance_mode("Dark")
ctk.set_default_color_theme("blue")

class PauseDownloadException(Exception):
    """Internal exception used to pause the download."""
    pass

class VideoDownloaderApp(ctk.CTk):
    def __init__(self):
        super().__init__()

        # Window Setup
        self.title("Modern Video Downloader")
        self.geometry("800x600") 
        self.minsize(700, 500)
        
        # Color constants
        self.ACTIVE_PROGRESS_COLOR = "#3B8ED0"

        # State Variables
        self.event_queue = queue.Queue()
        self.current_info = None 
        self.download_thread = None
        self.is_downloading = False
        self.is_paused = False
        self.last_url = None
        self.last_quality = "best"
        self.fetch_after_id = None
        self.download_dir = str(Path.home() / "Downloads")
        self.downloaded_file_path = None
        self.current_download_urls = [] 
        
        # Playlist State
        self.is_playlist = False
        self.playlist_items = [] 
        self.playlist_vars = []  
        self.playlist_select_all_var = None

        # UI Variables
        self.url_var = tk.StringVar()
        self.status_var = tk.StringVar(value="Ready")
        self.progress_var = tk.DoubleVar(value=0.0)
        self.quality_var = tk.StringVar(value="Best Quality")

        # --- Main Layout ---
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self.main_container = ctk.CTkFrame(self, corner_radius=0, fg_color="transparent")
        self.main_container.grid(row=0, column=0, sticky="nsew", padx=25, pady=25)
        self.main_container.grid_columnconfigure(0, weight=1)
        self.main_container.grid_rowconfigure(3, weight=0) 

        self._build_ui()
        
        # Initial reset to ensure 0% is invisible
        self._reset_download_button()
        
        # Start Event Loop
        self._poll_queue()

    def _build_ui(self):
        # 1. Header Title
        self.header_label = ctk.CTkLabel(
            self.main_container, 
            text="Video Downloader", 
            font=ctk.CTkFont(size=24, weight="bold")
        )
        self.header_label.grid(row=0, column=0, sticky="w", pady=(0, 20))

        # 2. URL Input
        self.url_entry = ctk.CTkEntry(
            self.main_container, 
            textvariable=self.url_var,
            placeholder_text="Paste URL (Video or Playlist)...",
            height=50,
            font=ctk.CTkFont(size=14),
            border_width=2
        )
        self.url_entry.grid(row=1, column=0, sticky="ew", pady=(0, 15))
        
        self.url_entry.bind("<KeyRelease>", self.on_url_change)
        self.url_entry.bind("<Return>", lambda e: self.fetch_info(auto=True))

        # 3. Settings Row
        self.settings_frame = ctk.CTkFrame(self.main_container, fg_color="transparent")
        self.settings_frame.grid(row=2, column=0, sticky="ew", pady=(0, 20))
        self.settings_frame.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(self.settings_frame, text="Save to:", text_color="gray70").grid(row=0, column=0, padx=(0, 10))
        
        self.folder_path_lbl = ctk.CTkLabel(
            self.settings_frame, 
            text=self.download_dir, 
            font=ctk.CTkFont(size=12, weight="bold"),
            anchor="w"
        )
        self.folder_path_lbl.grid(row=0, column=1, sticky="ew")

        self.folder_btn = ctk.CTkButton(
            self.settings_frame, 
            text="Change Folder", 
            width=100,
            height=30,
            fg_color="#333333", 
            hover_color="#444444",
            command=self.change_download_folder
        )
        self.folder_btn.grid(row=0, column=2, padx=(10, 0))

        # 4. Info Area (Dynamic Content)
        self.info_frame = ctk.CTkFrame(self.main_container, corner_radius=10)
        self.info_frame.grid(row=3, column=0, sticky="ew", pady=(0, 20)) 
        self.info_frame.grid_columnconfigure(0, weight=1)
        self.info_frame.grid_rowconfigure(0, weight=1)

        # Default content for Info Area (Placeholder)
        self.placeholder_label = ctk.CTkLabel(
            self.info_frame,
            text="Waiting for URL...",
            text_color="gray50"
        )
        self.placeholder_label.grid(row=0, column=0, sticky="nsew")

        # 5. Progress Section
        self.progress_frame = ctk.CTkFrame(self.main_container, fg_color="transparent")
        self.progress_frame.grid(row=4, column=0, sticky="ew", pady=(0, 10))
        self.progress_frame.grid_columnconfigure(0, weight=1)

        self.status_lbl = ctk.CTkLabel(self.progress_frame, textvariable=self.status_var, text_color="gray70", anchor="w")
        self.status_lbl.grid(row=0, column=0, sticky="w")

        self.percent_lbl = ctk.CTkLabel(self.progress_frame, text="0%", font=ctk.CTkFont(weight="bold"), anchor="e")
        self.percent_lbl.grid(row=0, column=1, sticky="e")

        self.progress_bar = ctk.CTkProgressBar(
            self.main_container, 
            height=12, 
            # Initialize with the standard color, but it will be overwritten by _reset_download_button()
            progress_color=self.ACTIVE_PROGRESS_COLOR 
        )
        self.progress_bar.grid(row=5, column=0, sticky="ew", pady=(0, 25))
        self.progress_bar.set(0)

        # 6. Action Buttons
        self.btn_frame = ctk.CTkFrame(self.main_container, fg_color="transparent")
        self.btn_frame.grid(row=6, column=0, sticky="ew")
        self.btn_frame.grid_columnconfigure(0, weight=1)

        self.download_btn = ctk.CTkButton(
            self.btn_frame, 
            text="Start Download", 
            font=ctk.CTkFont(size=16, weight="bold"),
            height=50,
            fg_color="#2CC985", 
            hover_color="#229e68",
            state="disabled",
            command=self.start_download
        )
        self.download_btn.grid(row=0, column=0, sticky="ew", padx=(0, 10))

        self.pause_btn = ctk.CTkButton(
            self.btn_frame,
            text="Pause",
            height=50,
            width=100,
            fg_color="#D94551",
            hover_color="#a8323c",
            state="disabled",
            command=self.toggle_pause
        )
        self.pause_btn.grid(row=0, column=1)

    # --- UI Helpers ---

    def _clear_info_frame(self):
        for widget in self.info_frame.winfo_children():
            widget.destroy()

    def _show_loading_ui(self):
        self._clear_info_frame()
        self.info_frame.grid_columnconfigure(0, weight=1)
        self.info_frame.configure(height=180) 
        lbl = ctk.CTkLabel(self.info_frame, text="Fetching video info...", text_color="gray70")
        lbl.grid(row=0, column=0, sticky="nsew", pady=50)

    def _show_single_video_ui(self, info):
        self._clear_info_frame()
        self.info_frame.grid_columnconfigure(1, weight=1) 
        self.current_info = info 

        # Thumbnail
        self.thumb_label = ctk.CTkLabel(
            self.info_frame, 
            text="Loading Image...", 
            width=240, 
            height=135,
            fg_color="#1a1a1a", 
            corner_radius=8
        )
        self.thumb_label.grid(row=0, column=0, rowspan=2, padx=15, pady=15, sticky="n")

        # Title
        title = info.get("title", "Unknown Title")
        self.title_label = ctk.CTkLabel(
            self.info_frame, 
            text=title, 
            font=ctk.CTkFont(size=16, weight="bold"),
            anchor="nw",
            wraplength=300,
            justify="left"
        )
        self.title_label.grid(row=0, column=1, sticky="nw", padx=(0, 15), pady=(15, 5)) 

        # Quality
        formats = info.get("formats", [])
        heights = sorted({f.get("height") for f in formats if f.get("height")}, reverse=True)
        options = ["Best Quality"] + [f"{h}p" for h in heights]
        
        self.quality_combo = ctk.CTkComboBox(
            self.info_frame,
            variable=self.quality_var,
            values=options,
            width=200,
            command=self.on_quality_change 
        )
        self.quality_combo.grid(row=1, column=1, sticky="nw", padx=(0, 15), pady=(0, 15))
        self.quality_combo.set("Best Quality")

        # Load Thumbnail Image async
        thumb_url = info.get("thumbnail")
        if thumb_url:
            threading.Thread(target=self._load_thumbnail_async, args=(thumb_url,), daemon=True).start()

    def _show_playlist_ui(self, info):
        self._clear_info_frame()
        self.info_frame.grid_columnconfigure(0, weight=1)
        self.info_frame.grid_rowconfigure(2, weight=1) 
        self.current_info = info 

        # --- Top Section: Thumbnail + Info + Quality ---
        top_frame = ctk.CTkFrame(self.info_frame, fg_color="transparent")
        top_frame.grid(row=0, column=0, sticky="ew", padx=15, pady=15)
        top_frame.grid_columnconfigure(1, weight=1)

        # Playlist Thumbnail (Left)
        self.thumb_label = ctk.CTkLabel(
            top_frame, 
            text="Playlist\nPreview", 
            width=160, 
            height=90,
            fg_color="#1a1a1a", 
            corner_radius=8
        )
        self.thumb_label.grid(row=0, column=0, rowspan=2, padx=(0, 15))

        # Playlist Title & Count
        title = info.get("title") or "Unknown Playlist"
        count = len(info.get("entries", []))
        
        ctk.CTkLabel(
            top_frame, 
            text=f"Playlist: {title}", 
            font=ctk.CTkFont(size=14, weight="bold"),
            anchor="w"
        ).grid(row=0, column=1, sticky="nw")

        ctk.CTkLabel(
            top_frame, 
            text=f"{count} Videos Found", 
            text_color="gray70",
            anchor="w"
        ).grid(row=1, column=1, sticky="nw")

        # Quality Selector (Right side of Top Section)
        quality_options = ["Best Quality", "4K (2160p)", "1440p", "1080p", "720p", "480p", "Audio Only"]
        
        self.quality_combo = ctk.CTkComboBox(
            top_frame,
            variable=self.quality_var,
            values=quality_options,
            width=150,
            command=self.on_quality_change 
        )
        self.quality_combo.grid(row=0, column=2, rowspan=2, sticky="e")
        self.quality_combo.set("Best Quality")

        # --- Middle: Select All Checkbox ---
        control_frame = ctk.CTkFrame(self.info_frame, fg_color="transparent")
        control_frame.grid(row=1, column=0, sticky="ew", padx=15, pady=(0, 5))
        
        self.playlist_select_all_var = ctk.BooleanVar(value=True)
        select_all = ctk.CTkCheckBox(
            control_frame, 
            text="Select All", 
            variable=self.playlist_select_all_var,
            command=self._toggle_all_playlist,
            width=80,
            font=ctk.CTkFont(size=12, weight="bold")
        )
        select_all.pack(side="right")

        # --- Bottom: Scrollable List ---
        self.scroll_frame = ctk.CTkScrollableFrame(self.info_frame, fg_color="transparent", height=200)
        self.scroll_frame.grid(row=2, column=0, sticky="nsew", padx=10, pady=(0, 10))
        
        self.playlist_items = []
        self.playlist_vars = []
        
        entries = info.get("entries", [])
        for i, entry in enumerate(entries):
            if not entry: continue
            
            vid_title = entry.get("title", f"Video {i+1}")
            vid_url = entry.get("url") or entry.get("id")
            if vid_url and "://" not in vid_url:
                 vid_url = f"https://www.youtube.com/watch?v={vid_url}"

            var = ctk.BooleanVar(value=True)
            chk = ctk.CTkCheckBox(self.scroll_frame, text=vid_title, variable=var)
            chk.grid(row=i, column=0, sticky="w", pady=2, padx=5)
            
            self.playlist_vars.append(var)
            self.playlist_items.append({"title": vid_title, "url": vid_url})

        # Load Thumbnail
        thumb_url = info.get("thumbnail")
        if not thumb_url and entries:
            first_entry = entries[0]
            if first_entry:
                thumb_url = first_entry.get("thumbnails", [{}])[-1].get("url")
        
        if thumb_url:
            threading.Thread(target=self._load_thumbnail_async, args=(thumb_url, (160, 90)), daemon=True).start()


    def _load_thumbnail_async(self, url, size=(240, 135)):
        try:
            response = requests.get(url, timeout=5)
            img_data = BytesIO(response.content)
            pil_img = Image.open(img_data)
            ctk_img = ctk.CTkImage(light_image=pil_img, dark_image=pil_img, size=size)
            self.event_queue.put(("thumbnail", ctk_img))
        except:
            pass

    def _toggle_all_playlist(self):
        val = self.playlist_select_all_var.get()
        for var in self.playlist_vars:
            var.set(val)

    # --- Logic ---
    
    def on_quality_change(self, selected_value=None):
        if self.downloaded_file_path:
            self._reset_download_button()
            
        if self.current_info and not self.is_downloading and not self.is_paused:
             self.download_btn.configure(state="normal")
             
    def on_url_change(self, event=None):
        url = self.url_var.get().strip()
        
        if self.downloaded_file_path and url != self.last_url:
            self._reset_download_button()

        if self.fetch_after_id:
            self.after_cancel(self.fetch_after_id)
            self.fetch_after_id = None

        if url and ("." in url or "://" in url):
            self.fetch_after_id = self.after(800, lambda: self.fetch_info(auto=True))
        else:
            self._clear_info_frame()
            self.placeholder_label = ctk.CTkLabel(self.info_frame, text="Waiting for URL...", text_color="gray50")
            self.placeholder_label.grid(row=0, column=0, sticky="nsew")
            self.download_btn.configure(state="disabled")
            self.current_info = None 
            self.geometry("800x600")
            self.main_container.grid_rowconfigure(3, weight=0)
            self._reset_download_button()

    def change_download_folder(self):
        folder = filedialog.askdirectory(initialdir=self.download_dir)
        if folder:
            self.download_dir = folder
            self.folder_path_lbl.configure(text=self.download_dir)

    def _reset_download_button(self):
        self.download_btn.configure(
            text="Start Download", 
            command=self.start_download,
            fg_color="#2CC985", 
            hover_color="#229e68"
        )
        self.downloaded_file_path = None
        self.progress_bar.set(0)
        self.percent_lbl.configure(text="0%")
        self.status_var.set("Ready to download")
        
        # 💡 FIX: Set progress_color to the same color as the track (frame_low) 
        # to hide the 0% fill.
        self.progress_bar.configure(progress_color=self.info_frame.cget("fg_color")) 

    def fetch_info(self, auto=False):
        url = self.url_var.get().strip()
        if not url: return

        self.status_var.set("Fetching info...")
        self.download_btn.configure(state="disabled")
        self._show_loading_ui()
        self.geometry("800x900") 
        self.main_container.grid_rowconfigure(3, weight=1)

        threading.Thread(target=self._fetch_info_thread, args=(url,), daemon=True).start()

    def _fetch_info_thread(self, url):
        try:
            ydl_opts = {
                "quiet": True, 
                "skip_download": True, 
                "nocheckcertificate": True,
                "extract_flat": "in_playlist" 
            }
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(url, download=False)
            
            if 'entries' in info:
                self.event_queue.put(("playlist_info", info))
            else:
                self.event_queue.put(("single_info", info))
                
        except Exception as e:
            self.event_queue.put(("error", str(e)))

    def start_download(self):
        if self.is_downloading: return
        
        if not self.current_download_urls:
            if self.is_playlist:
                for i, item in enumerate(self.playlist_items):
                    if self.playlist_vars[i].get():
                        self.current_download_urls.append(item['url'])
                if not self.current_download_urls:
                    messagebox.showwarning("No Selection", "Please select at least one video.")
                    return
            else:
                url = self.url_var.get().strip()
                if url: self.current_download_urls.append(url)

        self.progress_bar.set(0)
        self.percent_lbl.configure(text="0%")
        self.status_var.set("Initializing...")
        
        self.is_downloading = True
        self.is_paused = False
        self.download_btn.configure(state="disabled")
        self.pause_btn.configure(state="normal", text="Pause")
        
        self.last_url = self.url_var.get()
        quality_sel = self.quality_var.get()
        
        # 💡 FIX: Set progress_color back to the active color when starting
        self.progress_bar.configure(progress_color=self.ACTIVE_PROGRESS_COLOR) 
        
        threading.Thread(
            target=self._download_manager_thread, 
            args=(self.current_download_urls, quality_sel), 
            daemon=True
        ).start()

    def toggle_pause(self):
        if self.is_downloading and not self.is_paused:
            self.is_paused = True
            self.status_var.set("Pausing...")
            
        elif not self.is_downloading and self.is_paused:
            self.is_downloading = True
            self.is_paused = False
            self.status_var.set("Resuming download...")
            self.pause_btn.configure(text="Pause")
            self.download_btn.configure(state="disabled")
            
            # Ensure color is active when resuming
            self.progress_bar.configure(progress_color=self.ACTIVE_PROGRESS_COLOR) 

            quality_sel = self.quality_var.get()
            threading.Thread(
                target=self._download_manager_thread, 
                args=(self.current_download_urls, quality_sel), 
                daemon=True
            ).start()

    def open_current_file(self):
        path = self.downloaded_file_path
        if not path: return
        try:
            if os.path.isdir(path) or os.path.exists(path):
                opener = "open" if sys.platform == "darwin" else "xdg-open"
                if sys.platform == "win32": os.startfile(path)
                else: subprocess.Popen([opener, path])
        except Exception as e:
            messagebox.showerror("Error", f"Cannot open: {e}")

    def _download_manager_thread(self, urls, quality_str):
        total_videos = len(urls)
        
        # Build format string (omitted for brevity, assume the previous implementation is here)
        if "Audio Only" in quality_str:
            fmt = "bestaudio/best"
        elif "Best Quality" in quality_str:
            fmt = "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best"
        elif "p" in quality_str:
            height = "".join(filter(str.isdigit, quality_str))
            fmt = f"bestvideo[height<={height}][ext=mp4]+bestaudio[ext=m4a]/best[height<={height}]"
        else:
             fmt = "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best"

        ydl_opts = {
            "format": fmt,
            "outtmpl": os.path.join(self.download_dir, "%(title)s [%(height)sp].%(ext)s"),
            "noplaylist": True,
            "progress_hooks": [self._progress_hook],
            "nocheckcertificate": True,
            "continuedl": True,  
            "overwrites": True 
        }

        try:
            for index, url in enumerate(urls):
                if not self.is_downloading and self.is_paused:
                    raise PauseDownloadException()

                self.event_queue.put(("batch_progress", (index + 1, total_videos)))
                
                with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                    ydl.download([url])
            
            self.event_queue.put(("done", True))
            
        except PauseDownloadException:
            self.event_queue.put(("paused", None))
        except Exception as e:
            self.event_queue.put(("error", f"Download Error: {e}"))

    def _progress_hook(self, d):
        if self.is_paused and d.get("status") == "downloading":
            raise PauseDownloadException()
        
        if d.get("status") == "finished":
            self.event_queue.put(("file_ready", d.get("filename")))
        elif d.get("status") == "downloading":
            self.event_queue.put(("progress", d))

    # --- Event Loop ---

    def _poll_queue(self):
        try:
            while True:
                kind, payload = self.event_queue.get_nowait()
                
                if kind == "single_info":
                    self.is_playlist = False
                    self.current_download_urls = [] 
                    self._show_single_video_ui(payload)
                    self._reset_download_button()
                    self.download_btn.configure(state="normal")
                    self.status_var.set("Ready to download")
                    self.geometry("800x550")
                    self.main_container.grid_rowconfigure(3, weight=0) 

                elif kind == "playlist_info":
                    self.is_playlist = True
                    self.current_download_urls = [] 
                    self._show_playlist_ui(payload)
                    self._reset_download_button()
                    self.download_btn.configure(state="normal")
                    self.status_var.set("Ready to download playlist")
                    self.geometry("800x900")
                    self.main_container.grid_rowconfigure(3, weight=1) 

                elif kind == "thumbnail":
                    self.thumb_label.configure(image=payload, text="")

                elif kind == "progress":
                    self._update_progress_ui(payload)
                
                elif kind == "batch_progress":
                    current, total = payload
                    self.status_var.set(f"Downloading video {current} of {total}...")

                elif kind == "file_ready":
                    self.downloaded_file_path = payload

                elif kind == "done":
                    self.status_var.set("All downloads complete!")
                    self.is_downloading = False
                    self.current_download_urls = [] 
                    self.progress_bar.set(1)
                    self.percent_lbl.configure(text="100%")
                    
                    self.downloaded_file_path = self.download_dir
                    self.download_btn.configure(
                        text="Open Folder", 
                        command=self.open_current_file, 
                        fg_color="#3B8ED0", 
                        hover_color="#36719F"
                    )
                    
                    self.download_btn.configure(state="normal")
                    self.pause_btn.configure(state="disabled")
                    # Ensure color is active when complete
                    self.progress_bar.configure(progress_color=self.ACTIVE_PROGRESS_COLOR)


                elif kind == "paused":
                    self.status_var.set("Download Paused")
                    self.is_downloading = False
                    self.pause_btn.configure(text="Resume")
                    # Set progress color back to the active one so the current progress is visible
                    self.progress_bar.configure(progress_color=self.ACTIVE_PROGRESS_COLOR)
                
                elif kind == "error":
                    self.status_var.set("Error occurred")
                    self.is_downloading = False
                    self.download_btn.configure(state="normal")
                    messagebox.showerror("Error", payload)

        except queue.Empty:
            pass
        self.after(100, self._poll_queue)

    def _update_progress_ui(self, d):
        total = d.get('total_bytes') or d.get('total_bytes_estimate', 0)
        downloaded = d.get('downloaded_bytes', 0)
        
        if total > 0:
            percentage = downloaded / total
            self.progress_bar.set(percentage)
            self.percent_lbl.configure(text=f"{int(percentage * 100)}%")
        
        speed = d.get("speed")
        if speed:
            speed_mb = speed / 1024 / 1024
            current_text = self.status_var.get()
            if "Downloading video" in current_text:
                prefix = current_text.split("...")[0]
                self.status_var.set(f"{prefix}... {speed_mb:.2f} MB/s")
            else:
                self.status_var.set(f"Downloading... {speed_mb:.2f} MB/s")

if __name__ == "__main__":
    app = VideoDownloaderApp()
    app.mainloop()