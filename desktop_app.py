from __future__ import annotations

import json
import threading
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from pathlib import Path

from ancient_arena.betting import calculate_bet
from ancient_arena.source_data import SourceDatabase
from ancient_arena.screen_analysis import analyze_screenshot, capture_primary_screen, detect_betting_screen_fast

APP_DIR = Path(__file__).resolve().parent
DB = SourceDatabase(APP_DIR / "data" / "source_db")


class AncientArenaAI(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Ancient Arena AI — 0.9.1 HISTORICAL DUEL MODEL")
        self.geometry("1180x800")
        self.minsize(1000, 680)
        self._configure_style()
        self.last_analysis_result = None
        self.last_prediction_summary = tk.StringVar(value="Последний LIVE-анализ: нет данных.")
        self.model_status = tk.StringVar(value="Модель дуэлей: проверка состояния…")

        title = ttk.Frame(self, padding=(16, 12, 16, 8))
        title.pack(fill="x")
        ttk.Label(title, text="ANCIENT ARENA AI", font=("Segoe UI", 18, "bold")).pack(anchor="w")
        ttk.Label(title, text="Помощник для анализа данных карты и расчёта ставок • без автоматического управления героем",
                  font=("Segoe UI", 9)).pack(anchor="w", pady=(2, 0))

        warning = ttk.Frame(self, padding=(14, 8))
        warning.pack(fill="x", padx=12, pady=(0, 8))
        ttk.Label(warning,
                  text="База собрана из исходного архива build 1a5b3bb. В каталоге GitHub ветка ancient-arena связана с Workshop ID 3777806045, тогда как официальный сайт Season 4 ссылается на ID 3256445451. Совпадение сборок не подтверждено.",
                  foreground="#8b4d00", wraplength=1100).pack(anchor="w")

        self.tabs = ttk.Notebook(self)
        self.tabs.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        self._build_live_tab()
        self._build_betting_tab()
        self._build_database_tab()
        self._build_about_tab()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._refresh_model_status()

    def _configure_style(self):
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("Title.TLabel", font=("Segoe UI", 12, "bold"))
        style.configure("Result.TLabel", font=("Segoe UI", 10, "bold"))
        style.configure("Treeview", rowheight=25, font=("Segoe UI", 9))
        style.configure("Treeview.Heading", font=("Segoe UI", 9, "bold"))

    def _build_live_tab(self):
        tab = ttk.Frame(self.tabs, padding=14)
        self.tabs.add(tab, text="LIVE-анализ дуэли")

        top = ttk.Frame(tab)
        top.pack(fill="x", pady=(0, 10))
        ttk.Label(top, text="Снимок экрана → распознавание дуэлянтов → проверка доступных данных",
                  style="Title.TLabel").pack(anchor="w")
        ttk.Label(top, text="Программа только читает экран. Она не нажимает кнопки и не делает ставки.",
                  foreground="#555").pack(anchor="w", pady=(3, 0))

        controls = ttk.LabelFrame(tab, text="Захват игрового экрана", padding=10)
        controls.pack(fill="x", pady=(0, 10))
        controls.columnconfigure(0, weight=1)
        ttk.Button(controls, text="Снять экран игры и проанализировать", command=self._start_live_capture).grid(
            row=0, column=0, sticky="ew", padx=(0, 6), pady=3)
        ttk.Button(controls, text="Открыть готовый скриншот…", command=self._open_screen_file).grid(
            row=0, column=1, sticky="ew", padx=6, pady=3)
        ttk.Button(controls, text="Игровой режим / горячие клавиши", command=self._enable_game_hotkeys).grid(
            row=0, column=2, sticky="ew", padx=6, pady=3)
        ttk.Button(controls, text="Папка библиотеки иконок", command=self._open_icon_library).grid(
            row=1, column=0, sticky="ew", padx=(0, 6), pady=3)
        ttk.Button(controls, text="Обучить модель по истории матчей", command=self._start_model_training).grid(
            row=1, column=1, sticky="ew", padx=6, pady=3)
        self._auto_watch_button = ttk.Button(controls, text="Автопоиск окна ставок: включить", command=self._toggle_auto_watch)
        self._auto_watch_button.grid(row=0, column=3, sticky="ew", padx=(6, 0), pady=3)
        self.live_status = tk.StringVar(value="Готов. Открой окно ставок в Dota 2 и нажми «Снять экран игры».")
        ttk.Label(controls, textvariable=self.live_status, foreground="#245b8f", wraplength=1080).grid(
            row=1, column=0, columnspan=4, sticky="w", pady=(6, 0))
        ttk.Label(controls, textvariable=self.model_status, foreground="#8b4d00", wraplength=1080).grid(
            row=2, column=0, columnspan=4, sticky="w", pady=(3, 0))

        body = ttk.PanedWindow(tab, orient="horizontal")
        body.pack(fill="both", expand=True)
        left = ttk.LabelFrame(body, text="Последний снимок", padding=8)
        right = ttk.LabelFrame(body, text="Результат анализа", padding=8)
        body.add(left, weight=1)
        body.add(right, weight=2)
        self.live_preview = ttk.Label(left, text="Здесь появится снимок экрана", anchor="center", justify="center")
        self.live_preview.pack(fill="both", expand=True)
        self.live_preview_image = None
        self.live_result = tk.Text(right, wrap="word", height=24, font=("Segoe UI", 10), relief="solid", borderwidth=1)
        self.live_result.pack(fill="both", expand=True)
        self.live_result.insert("1.0", "Пока нет анализа.\n\nПеред первым прогнозом запусти «Обучить модель по истории матчей». Программа соберёт публичные результаты дуэлей Season 4, проверит качество модели и включит проценты только если проверка пройдена.\n\nЕсли нужно расширить распознавание иконок, запусти build_icon_library.bat, затем перезапусти приложение.\n\nПрограмма только читает экран и не нажимает кнопки ставок.")
        self.live_result.configure(state="disabled")

        note = ttk.Label(tab,
            text="Историческая модель использует агрегированные результаты дуэлей из публичной истории матчей. Это оценка относительной силы по прошлым матчам, а не точная симуляция конкретного боя; при низком качестве распознавания или недостатке обучающих данных прогноз отключается.",
            foreground="#8b4d00", wraplength=1100)
        note.pack(anchor="w", pady=(9, 0))
        self._hotkey_handles = []
        self._game_mode_overlay = None
        self._game_mode_result = None
        self._game_mode_busy = False
        self._game_mode_enabled = False
        self._auto_watch_enabled = False
        self._auto_watch_stop = threading.Event()
        self._auto_watch_thread = None

    def _start_model_training(self):
        import subprocess
        script = APP_DIR / "train_duel_model.bat"
        if not script.exists():
            messagebox.showerror("Обучение модели", "Не найден train_duel_model.bat в папке приложения.")
            return
        try:
            subprocess.Popen(["cmd.exe", "/c", "start", "", str(script)], cwd=str(APP_DIR), shell=False)
            self.live_status.set("Открылось отдельное окно: сбор истории Season 4 и проверка модели. Дождись сообщения об успешном обучении.")
        except Exception as exc:
            messagebox.showerror("Обучение модели", f"Не удалось запустить сбор данных: {exc}")

    def _open_icon_library(self):
        import os
        folder = APP_DIR / "data" / "icon_library"
        folder.mkdir(parents=True, exist_ok=True)
        os.startfile(str(folder))

    def _new_capture_dir(self, prefix="duel") -> Path:
        stamp = __import__("datetime").datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        path = APP_DIR / "captures" / f"{prefix}_{stamp}"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def _start_live_capture(self):
        self.live_status.set("Скрываю окно программы на мгновение, чтобы оно не попало в игровой снимок…")
        self.update_idletasks()
        self.withdraw()
        self.after(350, self._capture_and_analyze_hidden)

    def _capture_and_analyze_hidden(self):
        def worker():
            try:
                image = capture_primary_screen()
                capture_dir = self._new_capture_dir("manual")
                path = capture_dir / "screen.png"
                image.save(path)
                result = analyze_screenshot(image, DB, capture_dir)
                self.after(0, lambda: self._show_live_result(image, result, path))
            except Exception as exc:
                self.after(0, lambda: self._live_error(str(exc)))
        threading.Thread(target=worker, daemon=True).start()

    def _open_screen_file(self):
        path = filedialog.askopenfilename(
            title="Выбери скриншот окна подготовки к дуэли",
            filetypes=[("Изображения", "*.png *.jpg *.jpeg *.webp *.bmp"), ("Все файлы", "*.*")]
        )
        if not path:
            return
        def worker():
            try:
                from PIL import Image
                image = Image.open(path).convert("RGB")
                capture_dir = self._new_capture_dir("imported")
                result = analyze_screenshot(image, DB, capture_dir)
                self.after(0, lambda: self._show_live_result(image, result, Path(path)))
            except Exception as exc:
                self.after(0, lambda: self._live_error(str(exc)))
        self.live_status.set("Анализирую выбранный скриншот…")
        threading.Thread(target=worker, daemon=True).start()

    def _show_live_result(self, image, result, path: Path | None = None):
        self.last_analysis_result = result
        self._update_last_prediction_summary(result)
        self._refresh_model_status()
        self.deiconify()
        self.lift()
        self.live_status.set(f"Готово. Снимок: {path}" if path else "Анализ завершён.")
        try:
            from PIL import ImageTk
            preview = image.copy()
            preview.thumbnail((430, 560))
            self.live_preview_image = ImageTk.PhotoImage(preview)
            self.live_preview.configure(image=self.live_preview_image, text="")
        except Exception:
            self.live_preview.configure(text="Снимок сохранён, но предпросмотр недоступен.")

        lines = []
        if result.players:
            for p in result.players:
                lines.append(f"ДУЭЛЯНТ {p.side}")
                lines.append(f"Герой: {p.hero_name or 'не распознан'} (OCR {p.hero_confidence:.0%})")
                lines.append(f"Рейтинг профиля: {p.rating if p.rating is not None else 'не прочитан'}")
                lines.append(f"Всего игр: {p.total_games if p.total_games is not None else 'не прочитано'}")
                lines.append(f"Игр в сезоне: {p.season_games if p.season_games is not None else 'не прочитано'}")
                lines.append(f"Уровень героя: {p.hero_level if p.hero_level is not None else 'не прочитан'}")
                lines.append(f"Золото: {p.gold if p.gold is not None else 'не прочитано'}")
                lines.append(f"Обычные способности: {p.ability_count}; врождённая способность: {'есть' if p.innate and p.innate.occupied else 'не найдена'}")
                lines.append(f"Предметы/расходники: {p.item_count}")
                matched_abilities = [x.matched_name for x in p.abilities if x.occupied and x.matched_name]
                matched_items = [x.matched_name for x in p.items if x.occupied and x.matched_name]
                if p.innate and p.innate.matched_name:
                    matched_abilities.append(p.innate.matched_name + " (innate)")
                if p.neutral_item and p.neutral_item.matched_name:
                    matched_items.append(p.neutral_item.matched_name + " (neutral)")
                lines.append("Распознанные способности: " + (", ".join(matched_abilities) if matched_abilities else "нет подтверждённых совпадений"))
                lines.append("Распознанные предметы: " + (", ".join(matched_items) if matched_items else "нет подтверждённых совпадений"))
                if p.contact_sheet_path:
                    lines.append(f"Контактный лист иконок: {p.contact_sheet_path}")
                lines.append("")
        else:
            lines.append("Не удалось надёжно распознать двух дуэлянтов.")
            lines.append("")
        lines += ["ПРОГНОЗ", result.summary, f"Уровень уверенности: {result.confidence}", "", "ФАКТОРЫ"]
        lines += ["• " + x for x in result.factors] or ["Пока нет подтверждённых факторов."]
        if result.capture_dir:
            lines += ["", f"Снимки иконок сохранены в: {result.capture_dir}"]
        lines += ["", "РАСПОЗНАННЫЙ ТЕКСТ (для проверки)", result.ocr_text or "Текст не распознан."]
        self._set_text(self.live_result, "\n".join(lines))

    def _live_error(self, message: str):
        self.deiconify()
        self.live_status.set("Не удалось завершить анализ.")
        messagebox.showerror("LIVE-анализ", message)

    def _toggle_auto_watch(self):
        if self._auto_watch_enabled:
            self._auto_watch_enabled = False
            self._auto_watch_stop.set()
            self._auto_watch_button.configure(text="Автопоиск окна ставок: включить")
            if self._game_mode_overlay is not None:
                self._game_mode_overlay.withdraw()
            self.attributes("-alpha", 1.0)
            self.deiconify()
            self.lift()
            self.live_status.set("Автопоиск остановлен.")
            return

        self._auto_watch_enabled = True
        self._auto_watch_stop = threading.Event()
        self._auto_watch_button.configure(text="Остановить автопоиск ставок")
        self._create_game_overlay()
        if self._game_mode_result is not None:
            self._game_mode_result.configure(text="Автопоиск включён. Ожидаю две кнопки подтверждения ставки…")
        if hasattr(self, "_game_mode_footer"):
            self._game_mode_footer.configure(text="Автопоиск активен · закрой это окно, чтобы остановить")
        if self._game_mode_overlay is not None:
            self._game_mode_overlay.deiconify()
            self._game_mode_overlay.lift()
        self.attributes("-alpha", 0.0)
        self.withdraw()
        self.live_status.set("Автопоиск активен: проверяю экран примерно раз в 0,8 секунды. Анализ начнётся при появлении обеих панелей ставок.")
        self._auto_watch_thread = threading.Thread(target=self._auto_watch_loop, daemon=True)
        self._auto_watch_thread.start()

    def _auto_watch_loop(self):
        latched = False
        missing_frames = 0
        while self._auto_watch_enabled and not self._auto_watch_stop.is_set():
            try:
                image = capture_primary_screen()
                detected, ratios = detect_betting_screen_fast(image)
                if detected:
                    missing_frames = 0
                    if not latched:
                        latched = True
                        self.after(0, lambda: self._game_mode_result.configure(text="Окно ставок найдено. Считываю героев и извлекаю иконки…") if self._game_mode_result is not None else None)
                        capture_dir = self._new_capture_dir("auto")
                        image.save(capture_dir / "screen.png")
                        result = analyze_screenshot(image, DB, capture_dir)
                        self.after(0, lambda r=result: self._show_overlay_analysis(r))
                else:
                    missing_frames += 1
                    if missing_frames >= 3:
                        latched = False
                self._auto_watch_stop.wait(0.8)
            except Exception as exc:
                self.after(0, lambda msg=str(exc): self._show_overlay_error(msg))
                self._auto_watch_stop.wait(1.5)

    def _enable_game_hotkeys(self):
        if self._game_mode_enabled:
            messagebox.showinfo("Игровой режим", "Горячие клавиши уже включены: Ctrl+Shift+F8 — анализ, Ctrl+Shift+F9 — открыть программу.")
            return
        try:
            import keyboard
            handle_scan = keyboard.add_hotkey("ctrl+shift+f8", lambda: self.after(0, self._hotkey_scan))
            handle_show = keyboard.add_hotkey("ctrl+shift+f9", lambda: self.after(0, self._hotkey_show_app))
            self._hotkey_handles = [handle_scan, handle_show]
            self._game_mode_enabled = True
            self._create_game_overlay()
            if hasattr(self, "_game_mode_footer"):
                self._game_mode_footer.configure(text="Ctrl+Shift+F8 — снимок · Ctrl+Shift+F9 — вернуть программу")
            self.live_status.set("Игровой режим включён. Спрячь окно и нажми Ctrl+Shift+F8 во время ставки.")
            messagebox.showinfo("Игровой режим включён",
                "Ctrl+Shift+F8 — скрытый снимок экрана и анализ.\nCtrl+Shift+F9 — вернуть основное окно.\n\n" 
                "Для надёжного захвата запусти Dota 2 в режиме «Оконный без рамки». Если глобальные клавиши не срабатывают, попробуй запустить приложение от имени администратора.")
            # Keep the root window alive but fully transparent; the independent
            # floating Toplevel remains visible above the game.
            self.attributes("-alpha", 0.0)
            self.after(180, lambda: self._game_mode_overlay.deiconify() if self._game_mode_overlay is not None else None)
        except Exception as exc:
            messagebox.showerror("Горячие клавиши недоступны",
                "Не удалось включить глобальные горячие клавиши. Проверь установку пакета keyboard в requirements.txt.\n\n" + str(exc))

    def _create_game_overlay(self):
        if self._game_mode_overlay is not None:
            return
        overlay = tk.Toplevel(self)
        overlay.title("Ancient Arena AI LIVE")
        screen_w = self.winfo_screenwidth()
        overlay.geometry(f"430x250+{max(10, screen_w - 445)}+80")
        overlay.attributes("-topmost", True)
        overlay.configure(bg="#171321")
        overlay.protocol("WM_DELETE_WINDOW", self._disable_game_mode)
        tk.Label(overlay, text="ANCIENT ARENA AI · LIVE", bg="#171321", fg="#c9a7ff",
                 font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=12, pady=(10, 4))
        self._game_mode_result = tk.Label(overlay, text="Ожидаю окно ставок…", bg="#171321", fg="white",
                                          justify="left", anchor="w", wraplength=400, font=("Segoe UI", 9))
        self._game_mode_result.pack(fill="both", expand=True, padx=12, pady=4)
        self._game_mode_footer = tk.Label(overlay, text="Автопоиск ставок · закрой это окно, чтобы остановить",
                                           bg="#171321", fg="#aaa", font=("Segoe UI", 8))
        self._game_mode_footer.pack(anchor="w", padx=12, pady=(2, 10))
        self._game_mode_overlay = overlay

    def _hotkey_scan(self):
        if not self._game_mode_enabled or self._game_mode_busy:
            return
        self._game_mode_busy = True
        if self._game_mode_overlay is not None:
            self._game_mode_overlay.withdraw()
        self.after(300, self._hotkey_capture_worker)

    def _hotkey_capture_worker(self):
        def worker():
            try:
                image = capture_primary_screen()
                capture_dir = self._new_capture_dir("hotkey")
                image.save(capture_dir / "screen.png")
                result = analyze_screenshot(image, DB, capture_dir)
                self.after(0, lambda: self._show_overlay_analysis(result))
            except Exception as exc:
                self.after(0, lambda: self._show_overlay_error(str(exc)))
        threading.Thread(target=worker, daemon=True).start()

    def _show_overlay_analysis(self, result):
        self.last_analysis_result = result
        self._update_last_prediction_summary(result)
        self._refresh_model_status()
        if self._game_mode_result is not None:
            if len(result.players) == 2:
                a, b = result.players
                def recognized(player, kind):
                    slots = player.abilities if kind == "ability" else player.items
                    names = [slot.matched_name for slot in slots if slot.occupied and slot.matched_name]
                    extra = player.innate if kind == "ability" else player.neutral_item
                    if extra and extra.occupied and extra.matched_name:
                        names.append(extra.matched_name)
                    return ", ".join(names) if names else "пока нет подтверждённых совпадений"

                count_a = sum(bool(x.matched_name) for x in a.abilities if x.occupied) + sum(bool(x.matched_name) for x in a.items if x.occupied)
                count_b = sum(bool(x.matched_name) for x in b.abilities if x.occupied) + sum(bool(x.matched_name) for x in b.items if x.occupied)
                details = (f"Окно ставки: {'распознано' if result.betting_ui_detected else 'не подтверждено'}\n"
                           f"A: {a.hero_name or 'не распознан'} · рейтинг {a.rating or '—'} · иконок {count_a}\n"
                           f"   Способности: {recognized(a, 'ability')}\n"
                           f"   Предметы: {recognized(a, 'item')}\n"
                           f"B: {b.hero_name or 'не распознан'} · рейтинг {b.rating or '—'} · иконок {count_b}\n"
                           f"   Способности: {recognized(b, 'ability')}\n"
                           f"   Предметы: {recognized(b, 'item')}\n")
                model_factors = [x for x in result.factors if x.startswith("Факторы A ") or x.startswith("Факторы B ")]
                if model_factors:
                    compact = " · ".join(x.split(": ", 1)[-1][:75] for x in model_factors)
                    details += "Факторы: " + compact + "\n\n"
                else:
                    details += "\n"
            else:
                details = "Дуэлянты не распознаны.\n\n"
            self._game_mode_result.configure(text=details + result.summary + f"\nКачество: {result.confidence}")
        if self._game_mode_overlay is not None:
            self._game_mode_overlay.deiconify()
            self._game_mode_overlay.lift()
        self._game_mode_busy = False

    def _show_overlay_error(self, message: str):
        if self._game_mode_result is not None:
            self._game_mode_result.configure(text="Ошибка анализа: " + message)
        if self._game_mode_overlay is not None:
            self._game_mode_overlay.deiconify()
            self._game_mode_overlay.lift()
        self._game_mode_busy = False

    def _hotkey_show_app(self):
        if self._game_mode_overlay is not None:
            self._game_mode_overlay.withdraw()
        self.attributes("-alpha", 1.0)
        self.deiconify()
        self.lift()

    def _disable_game_mode(self):
        self._auto_watch_enabled = False
        if hasattr(self, "_auto_watch_stop"):
            self._auto_watch_stop.set()
        if hasattr(self, "_auto_watch_button"):
            self._auto_watch_button.configure(text="Автопоиск окна ставок: включить")
        try:
            import keyboard
            for handle in self._hotkey_handles:
                keyboard.remove_hotkey(handle)
        except Exception:
            pass
        self._hotkey_handles = []
        self._game_mode_enabled = False
        if self._game_mode_overlay is not None:
            self._game_mode_overlay.destroy()
            self._game_mode_overlay = None
            self._game_mode_result = None
        self.attributes("-alpha", 1.0)
        self.deiconify()
        self.live_status.set("Игровой режим выключен.")

    def _build_betting_tab(self):
        tab = ttk.Frame(self.tabs, padding=14)
        self.tabs.add(tab, text="Калькулятор ставок")

        left = ttk.LabelFrame(tab, text="Параметры текущей дуэли", padding=12)
        left.pack(side="left", fill="y", padx=(0, 12))
        right = ttk.Frame(tab)
        right.pack(side="left", fill="both", expand=True)

        self.bet_vars = {
            "round": tk.StringVar(value="1"),
            "teams": tk.StringVar(value="8"),
            "gold": tk.StringVar(value="10000"),
            "bets_a": tk.StringVar(value="0"),
            "bets_b": tk.StringVar(value="0"),
            "stake": tk.StringVar(value="1000"),
            "free_count": tk.StringVar(value="1"),
            "probability": tk.StringVar(value=""),
            "side": tk.StringVar(value="A"),
        }
        fields = [
            ("Номер раунда (1–120)", "round"),
            ("Активных команд", "teams"),
            ("Твоё текущее золото", "gold"),
            ("Ставки других игроков на A", "bets_a"),
            ("Ставки других игроков на B", "bets_b"),
            ("Твоя предполагаемая ставка", "stake"),
            ("Бесплатных ставок дуэлянтов на сторону", "free_count"),
            ("Твоя оценка шанса победы, % (необязательно)", "probability"),
        ]
        for row, (label, key) in enumerate(fields):
            ttk.Label(left, text=label).grid(row=row, column=0, sticky="w", pady=(3, 1))
            ttk.Entry(left, textvariable=self.bet_vars[key], width=24).grid(row=row, column=1, sticky="ew", pady=(3, 1))
        ttk.Label(left, text="На кого ставишь?").grid(row=8, column=0, sticky="w", pady=(8, 1))
        side_frame = ttk.Frame(left)
        side_frame.grid(row=8, column=1, sticky="w", pady=(8, 1))
        ttk.Radiobutton(side_frame, text="Дуэлянт A", variable=self.bet_vars["side"], value="A").pack(side="left")
        ttk.Radiobutton(side_frame, text="Дуэлянт B", variable=self.bet_vars["side"], value="B").pack(side="left")
        self.last_duel = tk.BooleanVar(value=False)
        self.is_duelist = tk.BooleanVar(value=False)
        ttk.Checkbutton(left, text="Это последняя дуэль", variable=self.last_duel).grid(row=9, column=0, columnspan=2, sticky="w", pady=(7, 0))
        ttk.Checkbutton(left, text="Я один из двух дуэлянтов", variable=self.is_duelist).grid(row=10, column=0, columnspan=2, sticky="w")
        ttk.Label(left, textvariable=self.last_prediction_summary, wraplength=300, foreground="#245b8f").grid(
            row=11, column=0, columnspan=2, sticky="w", pady=(10, 0))
        ttk.Button(left, text="Взять вероятность из последнего LIVE-анализа", command=self._use_last_prediction).grid(
            row=12, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        ttk.Button(left, text="Рассчитать выплату и EV", command=self._calculate_bet).grid(
            row=13, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        ttk.Label(left, text="Суммы A/B — ставки других игроков без твоей ставки. Вероятность можно ввести вручную или перенести из последнего LIVE-прогноза.",
                  wraplength=300, foreground="#555").grid(row=14, column=0, columnspan=2, sticky="w", pady=(12, 0))

        ttk.Label(right, text="Результат расчёта", style="Title.TLabel").pack(anchor="w", pady=(0, 8))
        self.bet_result = tk.Text(right, wrap="word", height=24, font=("Consolas", 10), relief="solid", borderwidth=1)
        self.bet_result.pack(fill="both", expand=True)
        self.bet_result.insert("1.0", "Заполни параметры слева и нажми «Рассчитать выплату».\n\n"
                               "Калькулятор следует Lua-коду из архива: начальный пул, реальные ставки, последовательные бесплатные ставки дуэлянтов и доля победившей стороны.\n\n"
                               "Вероятность победы не угадывается программой: при желании введи собственную оценку, чтобы увидеть математическое ожидание.")
        self.bet_result.configure(state="disabled")

    @staticmethod
    def _int_value(value: str, label: str) -> int:
        try:
            return int(value.strip())
        except Exception as exc:
            raise ValueError(f"Поле «{label}» должно быть целым числом") from exc

    def _refresh_model_status(self):
        path = APP_DIR / "data" / "duel_model.json"
        if not path.exists():
            self.model_status.set("Модель дуэлей: не обучена. Нажми «Обучить модель по истории матчей».")
            return
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            metrics = data.get("metrics", {})
            if not data.get("ready"):
                self.model_status.set("Модель дуэлей: последняя версия не прошла проверку; проценты отключены.")
                return
            self.model_status.set(
                f"Модель готова: {metrics.get('samples', 0)} игроков, {metrics.get('duels', 0)} результатов, "
                f"AUC {metrics.get('test_auc', 0):.2f}, прирост признаков билда/героя {metrics.get('build_lift', 0):+.2f}."
            )
        except Exception:
            self.model_status.set("Модель дуэлей: файл повреждён или не читается; прогноз отключён.")

    def _update_last_prediction_summary(self, result):
        if result is None or len(result.players) != 2:
            self.last_prediction_summary.set("Последний LIVE-анализ: нет распознанной пары.")
            return
        a, b = result.players
        pair = f"{a.hero_name or 'A'} vs {b.hero_name or 'B'}"
        if result.probability_a is None:
            self.last_prediction_summary.set(f"Последний LIVE: {pair}; проверенной вероятности нет.")
        else:
            self.last_prediction_summary.set(f"Последний LIVE: {pair}; A {result.probability_a:.0%} / B {1-result.probability_a:.0%}.")

    def _use_last_prediction(self):
        result = self.last_analysis_result
        if result is None or result.probability_a is None:
            messagebox.showwarning("Нет прогноза", "Последний LIVE-анализ не содержит проверенной вероятности. Сначала проанализируй дуэль и убедись, что историческая модель прошла проверку.")
            return
        probability = result.probability_a if self.bet_vars["side"].get() == "A" else 1.0 - result.probability_a
        self.bet_vars["probability"].set(f"{probability * 100:.1f}")
        self.live_status.set(f"В калькулятор перенесена вероятность стороны {self.bet_vars['side'].get()}: {probability:.1%} из последнего LIVE-анализа.")

    def _calculate_bet(self):
        try:
            v = self.bet_vars
            prob_raw = v["probability"].get().strip()
            result = calculate_bet(
                round_number=self._int_value(v["round"].get(), "Номер раунда"),
                active_teams=self._int_value(v["teams"].get(), "Активных команд"),
                current_gold=self._int_value(v["gold"].get(), "Текущее золото"),
                other_bets_a=self._int_value(v["bets_a"].get(), "Ставки A"),
                other_bets_b=self._int_value(v["bets_b"].get(), "Ставки B"),
                proposed_stake=self._int_value(v["stake"].get(), "Твоя ставка"),
                target_side=v["side"].get(),
                free_duelists_per_side=self._int_value(v["free_count"].get(), "Бесплатные ставки"),
                estimated_probability_percent=float(prob_raw.replace(",", ".")) if prob_raw else None,
                is_last_duel=self.last_duel.get(),
                is_duelist=self.is_duelist.get(),
            )
            lines = [
                f"Начальный пул карты:       {result.initial_pool:,.2f} золота",
                f"Реальные ставки вручную:   {result.manual_pool:,.0f} золота",
                f"Бесплатные ставки A:       {result.free_bets_a:,.0f} золота",
                f"Бесплатные ставки B:       {result.free_bets_b:,.0f} золота",
                f"ИТОГОВЫЙ ПУЛ:              {result.final_pool:,.2f} золота",
                "",
                f"Сумма ставок на A:         {result.side_total_a:,.0f} золота",
                f"Сумма ставок на B:         {result.side_total_b:,.0f} золота",
                f"Твоя ставка после лимита:  {result.actual_stake:,.0f} золота",
                f"Максимум по лимиту 50%:    {result.max_allowed_stake:,.0f} золота",
                "",
                f"Выплата, если выбранная сторона победит: {result.payout_if_win:,.0f} золота",
                f"Чистый результат при победе:            +{result.net_profit_if_win:,.0f} золота",
                f"Потеря при поражении:                   -{result.loss_if_lose:,.0f} золота",
            ]
            if result.break_even_probability is not None:
                lines.append(f"Точка безубыточности:                   {result.break_even_probability:.2%} вероятности победы")
            if result.estimated_probability is not None:
                lines += [
                    "",
                    f"Использованная вероятность: {result.estimated_probability:.1%}",
                    f"Мат. ожидание чистого результата: {result.expected_net:+,.1f} золота",
                    f"Ожидаемая доходность к ставке: {result.expected_roi:+.2%}",
                ]
            if result.free_duelist_bonus_if_win_a or result.free_duelist_bonus_if_win_b:
                lines += [
                    "",
                    "Дополнительный бонус бесплатной ставки дуэлянта:",
                    f"A: {result.free_duelist_bonus_if_win_a:,.0f} | B: {result.free_duelist_bonus_if_win_b:,.0f} золота",
                    "Этот бонус относится к бесплатной ставке самого дуэлянта, а не к ставкам зрителей.",
                ]
            lines += ["", "Пояснения:"] + ["• " + x for x in result.notes]
            self._set_text(self.bet_result, "\n".join(lines))
        except Exception as exc:
            messagebox.showerror("Не удалось рассчитать", str(exc))

    def _build_database_tab(self):
        tab = ttk.Frame(self.tabs, padding=12)
        self.tabs.add(tab, text="База карты")
        top = ttk.Frame(tab)
        top.pack(fill="x", pady=(0, 8))
        self.db_kind = tk.StringVar(value="abilities")
        self.db_query = tk.StringVar(value="")
        ttk.Label(top, text="Категория:").pack(side="left")
        selector = ttk.Combobox(top, textvariable=self.db_kind, state="readonly", width=18,
                                values=["abilities", "items", "creeps", "heroes", "waves"])
        selector.pack(side="left", padx=(6, 12))
        ttk.Label(top, text="Поиск по ID / полям:").pack(side="left")
        search = ttk.Entry(top, textvariable=self.db_query, width=38)
        search.pack(side="left", padx=6)
        ttk.Button(top, text="Найти", command=self._search_db).pack(side="left", padx=5)
        search.bind("<Return>", lambda _e: self._search_db())

        pane = ttk.Panedwindow(tab, orient="horizontal")
        pane.pack(fill="both", expand=True)
        list_frame = ttk.Frame(pane)
        detail_frame = ttk.Frame(pane)
        pane.add(list_frame, weight=3)
        pane.add(detail_frame, weight=2)
        self.db_tree = ttk.Treeview(list_frame, columns=("id", "summary"), show="headings")
        self.db_tree.heading("id", text="Ключ / ID")
        self.db_tree.heading("summary", text="Краткие параметры")
        self.db_tree.column("id", width=260, stretch=False)
        self.db_tree.column("summary", width=500, stretch=True)
        yscroll = ttk.Scrollbar(list_frame, orient="vertical", command=self.db_tree.yview)
        self.db_tree.configure(yscrollcommand=yscroll.set)
        self.db_tree.pack(side="left", fill="both", expand=True)
        yscroll.pack(side="right", fill="y")
        self.db_tree.bind("<<TreeviewSelect>>", self._show_db_record)
        ttk.Label(detail_frame, text="Полная запись источника", style="Title.TLabel").pack(anchor="w", pady=(0, 6))
        self.db_detail = tk.Text(detail_frame, wrap="word", font=("Consolas", 9), width=48)
        self.db_detail.pack(fill="both", expand=True)
        self.db_detail.insert("1.0", "Выбери запись слева, чтобы увидеть распарсенные поля.")
        self.db_detail.configure(state="disabled")
        self.db_rows = {}
        self._search_db()

    def _search_db(self):
        kind = self.db_kind.get()
        rows = DB.search(kind, self.db_query.get())
        self.db_tree.delete(*self.db_tree.get_children())
        self.db_rows = {}
        for i, (key, summary, full) in enumerate(rows):
            iid = f"row{i}"
            self.db_tree.insert("", "end", iid=iid, values=(key, summary))
            self.db_rows[iid] = (key, full)
        self._set_text(self.db_detail, f"Найдено записей: {len(rows)}\n\nВыбери строку для просмотра деталей.")

    def _show_db_record(self, _event=None):
        selected = self.db_tree.selection()
        if not selected:
            return
        key, value = self.db_rows[selected[0]]
        self._set_text(self.db_detail, f"{key}\n\n" + json.dumps(value, ensure_ascii=False, indent=2, default=str))

    def _build_about_tab(self):
        tab = ttk.Frame(self.tabs, padding=18)
        self.tabs.add(tab, text="О программе")
        ttk.Label(tab, text="Ancient Arena AI 0.9.1 HISTORICAL DUEL MODEL", style="Title.TLabel").pack(anchor="w")
        ttk.Label(tab, text="Автопоиск окна ставок, OCR-распознавание дуэлянтов, сопоставление иконок по официальной Wiki, историческая модель относительной силы дуэлянтов, калькулятор ставок и просмотр базы карты.", wraplength=900).pack(anchor="w", pady=(4, 10))
        ttk.Label(tab, text="Состав локальной базы", style="Title.TLabel").pack(anchor="w")
        for line in DB.describe_counts():
            ttk.Label(tab, text="• " + line).pack(anchor="w")
        ttk.Label(tab, text="",).pack(pady=5)
        ttk.Label(tab, text=f"Источник: архив {DB.report.get('archive', 'не указан')} | build {DB.report.get('source_build', 'не указан')} | GitHub branch ancient-arena → Workshop 3777806045").pack(anchor="w")
        ttk.Label(tab, text="Импорт KeyValues не запускает Lua-код. Волны извлечены структурно, динамические подстановки Lua не вычислялись.",
                  wraplength=950, foreground="#555").pack(anchor="w", pady=(6, 0))
        ttk.Label(tab, text="Версия 0.9.1 исправляет сбор истории матчей и добавляет сбор публичной истории матчей и модель на агрегированных результатах дуэлей. Проценты появляются только после успешной проверки модели и достаточного распознавания билдов. Это статистическая оценка, не симуляция боя. Программа не управляет игрой и не ставит за игрока.",
                  wraplength=950, foreground="#8b4d00").pack(anchor="w", pady=(10, 0))
        ttk.Label(tab, text="Важно: переданный исходный архив GitHub связан с Workshop ID 3777806045, тогда как официальная страница Season 4 указывает 3256445451. Совпадение этих сборок не подтверждено; для текущих иконок используется официальная Wiki, а исходные игровые параметры из архива могут отличаться от live-карты.",
                  wraplength=950).pack(anchor="w", pady=(10, 0))

    def _on_close(self):
        try:
            if getattr(self, "_game_mode_enabled", False) or getattr(self, "_auto_watch_enabled", False):
                self._disable_game_mode()
        except Exception:
            pass
        self.destroy()

    @staticmethod
    def _set_text(widget: tk.Text, value: str):
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.insert("1.0", value)
        widget.configure(state="disabled")


def main():
    app = AncientArenaAI()
    app.mainloop()


if __name__ == "__main__":
    main()
