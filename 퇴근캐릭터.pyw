import json
import math
import os
import random
import shutil
import subprocess
import tkinter as tk
from tkinter import filedialog, font as tkfont, messagebox, simpledialog
from datetime import datetime

# ===== 설정 =====
OFF_HOUR, OFF_MIN = 17, 30        # 퇴근 시간 (메뉴에서 바꾸면 settings.json에 저장됨)
IMAGE_FILE = "character.png"      # 기본 캐릭터 이미지
CHAR_FOLDER = "캐릭터"             # 이 폴더 안의 PNG/JPG/GIF가 번갈아 나옴 (JPG는 흰 배경 자동 제거)
ROTATE_MIN = 30                   # 기본 캐릭터 바뀌는 간격(분), 0이면 안 바뀜
MAX_SIZE = 200                    # 캐릭터 최대 크기(px)
TRANSPARENT = "#201a30"           # 투명 처리할 색
ALPHA_CUT = 140                   # 테두리 정리 기준 (높일수록 테두리를 더 깎음)
# ================

# ===== 말풍선 스타일 (우클릭 → 말풍선 스타일에서 선택) =====
#  fill: 바탕색  border: 테두리  text: 글자색  deco: 앞에 붙는 장식(heart/star/None)
#  snowcap: 위에 눈 쌓기  lights: 전구 색 (None이면 전구 없음)  tail: round(동글) / pointy(뾰족)
STYLES = {
    "딸기우유": dict(fill="#fff0f5", border="#ff8fb1", text="#e85a86", deco="heart", snowcap=False,
                 lights=["#ffb3c6", "#ffe08a", "#b8e6c9", "#a9d8ff"], tail="round"),
    "소복소복 눈": dict(fill="#ffffff", border="#8ec5f0", text="#4a7fc1", deco=None, snowcap=True,
                   lights=None, tail="round"),
    "반짝 별사탕": dict(fill="#fffaf0", border="#ffb84d", text="#d9822b", deco="star", snowcap=False,
                   lights=["#ff6b6b", "#ffd93d", "#6bcb77", "#4d96ff"], tail="round"),
    "클래식": dict(fill="#ffffff", border="#c62828", text="#1b5e20", deco=None, snowcap=False,
                lights=["#ff3b3b", "#ffd23f", "#3ddc84", "#4fc3ff"], tail="pointy"),
}
DEFAULT_STYLE = "딸기우유"
SNOW_COUNT = 14
FRAME_MS = 50
# ================================

BUBBLE_H, TAIL = 34, 20            # 말풍선 높이, 꼬리 공간
HERE = os.path.dirname(os.path.abspath(__file__))
SETTINGS = os.path.join(HERE, "settings.json")
CHAR_DIR = os.path.join(HERE, CHAR_FOLDER)
JPG_EXT = (".jpg", ".jpeg")
JPG_CACHE = os.path.join(HERE, "_jpg변환")          # 배경 지운 PNG 보관 폴더
JPG_SCRIPT = os.path.join(HERE, "jpg변환.ps1")

# 이미 켜져 있으면 하나 더 띄우지 않음
import ctypes
_mutex = ctypes.windll.kernel32.CreateMutexW(None, False, "Local\\퇴근캐릭터_single")
if ctypes.windll.kernel32.GetLastError() == 183:   # ERROR_ALREADY_EXISTS
    raise SystemExit

root = tk.Tk()
root.overrideredirect(True)
root.attributes("-topmost", True)
root.config(bg=TRANSPARENT)
root.attributes("-transparentcolor", TRANSPARENT)


# ---------- 설정 저장/불러오기 ----------
def load_settings():
    try:
        with open(SETTINGS, encoding="utf-8") as fp:
            return json.load(fp)
    except Exception:
        return {}


def save_settings(**kw):
    s = load_settings()
    s.update(kw)
    with open(SETTINGS, "w", encoding="utf-8") as fp:
        json.dump(s, fp, ensure_ascii=False, indent=2)


settings = load_settings()
try:
    OFF_HOUR, OFF_MIN = map(int, settings["off_time"].split(":"))
except Exception:
    pass
rotate_min = tk.IntVar(value=settings.get("rotate_min", ROTATE_MIN))


# ---------- 캐릭터 목록 ----------
def character_list():
    if not os.path.isdir(CHAR_DIR):
        os.makedirs(CHAR_DIR)
        if os.path.exists(os.path.join(HERE, IMAGE_FILE)):
            shutil.copy(os.path.join(HERE, IMAGE_FILE), CHAR_DIR)
    files = sorted(os.path.join(CHAR_DIR, n) for n in os.listdir(CHAR_DIR)
                   if n.lower().endswith((".png", ".gif") + JPG_EXT))
    if not files and os.path.exists(os.path.join(HERE, IMAGE_FILE)):
        files = [os.path.join(HERE, IMAGE_FILE)]
    return files


# ---------- 이미지 준비 (축소 + 반투명 테두리 정리) ----------
cache = {}   # 경로 → (수정시각, PhotoImage)


def load_scaled(path):
    img = tk.PhotoImage(file=path)
    big = max(img.width(), img.height())
    if big > MAX_SIZE:
        p, q = max(((p, q) for q in range(1, 11) for p in range(1, q + 1) if big * p / q <= MAX_SIZE),
                   key=lambda t: t[0] / t[1])
        if p > 1:
            img = img.zoom(p)
        img = img.subsample(q)
    return img


def clean_rows(img, y_from, y_to):
    # 투명색 창은 반투명을 표현 못해 배경색과 섞여 지저분해지므로 완전 투명/불투명으로 정리
    for y in range(y_from, y_to):
        for x in range(img.width()):
            a = int(img.tk.call(img, "get", x, y, "-withalpha")[3])
            if 0 < a < 255:
                img.transparency_set(x, y, a < ALPHA_CUT)


# ---------- JPG → 배경 지운 PNG 변환 (jpg변환.ps1 사용) ----------
def jpg_png(path):
    return os.path.join(JPG_CACHE, os.path.basename(path) + ".png")


def jpg_needs_convert(path):
    out = jpg_png(path)
    return not os.path.exists(out) or os.path.getmtime(out) < os.path.getmtime(path)


def jpg_convert_cmd(path):
    os.makedirs(JPG_CACHE, exist_ok=True)
    return ["powershell", "-NoProfile", "-File", JPG_SCRIPT, path, jpg_png(path)]


NO_WINDOW = 0x08000000   # 변환할 때 검은 창 안 뜨게


def source_now(path):
    """바로 읽을 수 있는 이미지 경로 (JPG면 필요 시 변환까지 기다림)."""
    if path.lower().endswith(JPG_EXT):
        if jpg_needs_convert(path):
            subprocess.run(jpg_convert_cmd(path), creationflags=NO_WINDOW)
        return jpg_png(path)
    return path


def prepare(path, done):
    """이미지를 준비해서 done(img)를 호출. 화면이 멈추지 않게 나눠서 처리."""
    mtime = os.path.getmtime(path)
    if path in cache and cache[path][0] == mtime:
        done(cache[path][1])
        return

    def load(src):
        try:
            img = load_scaled(src)
        except tk.TclError:
            done(None)
            return

        def step(y=0):
            clean_rows(img, y, min(y + 6, img.height()))
            if y + 6 < img.height():
                root.after(1, step, y + 6)
            else:
                cache[path] = (mtime, img)
                done(img)
        step()

    if path.lower().endswith(JPG_EXT) and jpg_needs_convert(path):
        proc = subprocess.Popen(jpg_convert_cmd(path), creationflags=NO_WINDOW)

        def wait():
            if proc.poll() is None:
                root.after(200, wait)
            elif os.path.exists(jpg_png(path)):
                load(jpg_png(path))
            else:
                done(None)
        wait()
    else:
        load(source_now(path))


chars = character_list()
if not chars:
    root.withdraw()
    messagebox.showerror("이미지 없음", f"'{CHAR_FOLDER}' 폴더에 PNG 이미지를 넣어주세요.")
    raise SystemExit

current = settings.get("current")
if current not in chars:
    current = chars[0]
try:
    first = load_scaled(source_now(current))
except tk.TclError:
    current = os.path.join(HERE, IMAGE_FILE)
    first = load_scaled(current)
clean_rows(first, 0, first.height())
cache[current] = (os.path.getmtime(current), first)
ih = first.height()

# ---------- 화면 구성 ----------
FONT_FAMILY = "Pretendard" if "Pretendard" in tkfont.families() else "맑은 고딕"   # 없으면 기본 글꼴
f = tkfont.Font(family=FONT_FAMILY, size=12, weight="bold")
W = max(MAX_SIZE, first.width(), f.measure("퇴근 9999분 전") + 64)
TOP = 12                           # 말풍선 위 여백 (눈 지붕·전구·흔들림 공간)
style_name = tk.StringVar(value=settings.get("style") if settings.get("style") in STYLES else DEFAULT_STYLE)
H = TOP + BUBBLE_H + TAIL + 4 + max(MAX_SIZE, ih)

canvas = tk.Canvas(root, width=W, height=H, bg=TRANSPARENT, highlightthickness=0)
canvas.pack()
char_item = canvas.create_image(W // 2, H, image=first, anchor="s")

flakes = []
for i in range(SNOW_COUNT):
    # 폰트 글자는 안티앨리어싱 때문에 테두리가 거뭇해져서, 선으로 직접 그린 눈송이 사용
    tag = f"flake{i}"
    cx, cy, s = random.uniform(0, W), random.uniform(0, H), random.choice([3, 3, 4])
    color = random.choice(["#ffffff", "#d6eeff", "#a8d8ff"])
    for dx, dy in ((s, 0), (0, s), (s * 0.7, s * 0.7), (s * 0.7, -s * 0.7)):
        canvas.create_line(cx - dx, cy - dy, cx + dx + 1, cy + dy + (1 if dy >= 0 else -1),
                           fill=color, width=1, tags=tag)
    flakes.append({"id": tag, "speed": random.uniform(0.6, 1.6),
                   "phase": random.uniform(0, 6.28), "sway": random.uniform(0.3, 0.9)})

lights = []      # (canvas id, 켜진 색, 꺼진 색)
tick = 0
bob = 0.0        # 현재 말풍선 흔들림 오프셋
hop = []         # 캐릭터 바뀔 때 깡충 뛰는 움직임 (프레임별 이동량)


def message():
    now = datetime.now()
    if now.weekday() >= 5:
        return "오늘은 쉬는 날!"
    off = now.replace(hour=OFF_HOUR, minute=OFF_MIN, second=0, microsecond=0)
    mins = math.ceil((off - now).total_seconds() / 60)
    return f"퇴근 {mins}분 전" if mins > 0 else "퇴근하세요!"


def mix(c1, c2, t):
    """두 색을 t 비율로 섞기 (전구 꺼진 색 만들 때 사용)."""
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(a, b))


draw_job = None


def draw():
    global lights, draw_job
    if draw_job:
        root.after_cancel(draw_job)
    canvas.delete("bubble")
    st = STYLES[style_name.get()]
    fill, border = st["fill"], st["border"]
    B = "bubble"
    text = message()
    tw = f.measure(text) + (52 if st["deco"] else 34)
    tail_len = 20 if st["tail"] == "round" else 8
    y1 = H - ih - 4 - tail_len - BUBBLE_H          # 캐릭터 머리 바로 위
    x1, x2, y2 = (W - tw) / 2, (W + tw) / 2, y1 + BUBBLE_H
    cx, cy = W / 2, (y1 + y2) / 2

    # 꼬리
    if st["tail"] == "round":                       # 동글동글 생각풍선 꼬리
        canvas.create_oval(cx - 6, y2 + 3, cx + 6, y2 + 13, fill=fill, outline=border, width=2, tags=B)
        canvas.create_oval(cx - 3, y2 + 16, cx + 3, y2 + 21, fill=fill, outline=border, width=2, tags=B)
    else:
        canvas.create_polygon(cx - 7, y2 - 2, cx + 7, y2 - 2, cx, y2 + tail_len,
                              fill=fill, outline=border, width=2, tags=B)

    # 알약 모양 몸통
    r = BUBBLE_H / 2
    pts = []
    for a in range(90, 271, 15):
        t = math.radians(a)
        pts += [x1 + r + r * math.cos(t), cy - r * math.sin(t)]
    for a in range(270, 451, 15):
        t = math.radians(a)
        pts += [x2 - r + r * math.cos(t), cy - r * math.sin(t)]
    canvas.create_polygon(pts, fill=fill, outline=border, width=2, tags=B)
    if st["tail"] != "round":
        canvas.create_line(cx - 5, y2, cx + 5, y2, fill=fill, width=4, tags=B)

    # 앞쪽 장식 + 글자
    tx = cx
    if st["deco"] == "heart":
        hp = []
        for i in range(0, 360, 12):
            t = math.radians(i)
            hx = 16 * math.sin(t) ** 3
            hy = 13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)
            hp += [x1 + 20 + hx / 2, cy - hy / 2]
        canvas.create_polygon(hp, fill=border, outline="", tags=B)
        tx = cx + 9
    elif st["deco"] == "star":
        sp = []
        for i in range(10):
            rr = 8 if i % 2 == 0 else 3.6
            t = math.radians(-90 + i * 36)
            sp += [x1 + 20 + rr * math.cos(t), cy + rr * math.sin(t)]
        canvas.create_polygon(sp, fill="#ffc93c", outline="", tags=B)
        tx = cx + 9
    canvas.create_text(tx, cy + 1, text=text, font=f, fill=st["text"], tags=B)

    # 눈 쌓인 지붕
    if st["snowcap"]:
        n = max(2, int((x2 - x1 - 30) // 13))
        for i in range(n + 1):
            x = x1 + 15 + i * (x2 - x1 - 30) / n
            rr = 7 if i % 2 else 9
            canvas.create_oval(x - rr, y1 - rr + 3, x + rr, y1 + rr + 3, fill="white", outline="", tags=B)
        canvas.create_line(x1 + 10, y1 + 1, x2 - 10, y1 + 1, fill="white", width=4, tags=B)

    # 전구 줄
    lights = []
    if st["lights"]:
        n = max(3, int((x2 - x1 - 30) // 15) + 1)
        for i in range(n):
            x = x1 + 15 + i * (x2 - x1 - 30) / (n - 1)
            sag = 3 if i % 2 else 0
            on = st["lights"][i % len(st["lights"])]
            lid = canvas.create_oval(x - 3.5, y1 + sag - 3, x + 3.5, y1 + sag + 5,
                                     fill=on, outline="", tags=B)
            lights.append((lid, on, mix(on, fill, 0.6)))

    canvas.move(B, 0, round(bob))
    canvas.tag_raise("bubble")
    now = datetime.now()
    draw_job = root.after((60 - now.second) * 1000 - now.microsecond // 1000 + 50, draw)  # 매 분 정각에 갱신


# ---------- 캐릭터 교체 ----------
rotate_job = None
switching = False


def schedule_rotate():
    global rotate_job
    if rotate_job:
        root.after_cancel(rotate_job)
        rotate_job = None
    if rotate_min.get() > 0:
        rotate_job = root.after(rotate_min.get() * 60 * 1000, next_character)


def show_character(path):
    global switching

    def done(img):
        global current, ih, switching, hop
        switching = False
        if img is None:          # 열 수 없는 파일은 건너뜀
            schedule_rotate()
            return
        current, ih = path, img.height()
        canvas.itemconfig(char_item, image=img)
        canvas.coords(char_item, W // 2, H)
        hop = [-4, -3, -2, -1, 0, 1, 2, 3, 4]   # 깡충!
        save_settings(current=path)
        draw()
        schedule_rotate()

    switching = True
    prepare(path, done)


def next_character():
    if switching:
        return
    chars = character_list()
    if len(chars) < 2 and current in chars:
        schedule_rotate()
        return
    i = chars.index(current) + 1 if current in chars else 0
    show_character(chars[i % len(chars)])


def add_characters():
    files = filedialog.askopenfilenames(
        title="추가할 캐릭터 이미지 선택 (여러 개 가능)",
        filetypes=[("이미지 (PNG, JPG, GIF)", "*.png *.jpg *.jpeg *.gif")])
    added, bad = [], []
    for src in files:
        if not src.lower().endswith(JPG_EXT):   # JPG는 나중에 변환하면서 확인
            try:
                tk.PhotoImage(file=src)
            except tk.TclError:
                bad.append(os.path.basename(src))
                continue
        dst = os.path.join(CHAR_DIR, os.path.basename(src))
        if os.path.abspath(src) != os.path.abspath(dst):
            shutil.copy(src, dst)
        added.append(dst)
    if bad:
        messagebox.showwarning("일부 실패", "열 수 없는 이미지는 건너뛰었어요:\n" + "\n".join(bad))
    if added:
        show_character(added[0])


def open_folder():
    character_list()   # 폴더가 없으면 만들어 둠
    os.startfile(CHAR_DIR)


def set_off_time():
    global OFF_HOUR, OFF_MIN
    current_text = f"{OFF_HOUR:02d}:{OFF_MIN:02d}"
    while True:
        s = simpledialog.askstring("퇴근 시간 설정", "퇴근 시간을 입력하세요 (예: 18:00)",
                                   initialvalue=current_text, parent=root)
        if s is None:
            return
        s = s.strip().replace("시", ":").replace("분", "").replace(" ", "")
        try:
            h, m = (s.split(":") + ["0"])[:2]
            h, m = int(h), int(m or 0)
            if 0 <= h <= 23 and 0 <= m <= 59:
                break
        except ValueError:
            pass
        messagebox.showerror("입력 오류", "18:00 처럼 시:분 형식으로 입력해주세요.", parent=root)
    OFF_HOUR, OFF_MIN = h, m
    save_settings(off_time=f"{h:02d}:{m:02d}")
    menu.entryconfig(OFF_TIME_INDEX, label=f"퇴근 시간 설정... ({h:02d}:{m:02d})")
    draw()  # 바로 반영


def on_rotate_change():
    save_settings(rotate_min=rotate_min.get())
    schedule_rotate()


# ---------- 애니메이션 ----------
def animate():
    global tick, bob
    tick += 1

    # 말풍선 둥실둥실 (±2px, 약 2.5초 주기)
    new_bob = 2 * math.sin(tick * FRAME_MS / 400)
    dy = round(new_bob) - round(bob)
    if dy:
        canvas.move("bubble", 0, dy)
    bob = new_bob

    # 캐릭터 바뀔 때 깡충
    if hop:
        canvas.move(char_item, 0, hop.pop(0))

    # 전구 깜빡임 (짝/홀 번갈아, 0.5초마다)
    if tick % (500 // FRAME_MS) == 0:
        phase = (tick // (500 // FRAME_MS)) % 2
        for k, (lid, on, off) in enumerate(lights):
            canvas.itemconfig(lid, fill=on if (k + phase) % 2 else off)

    # 눈송이 떨어지기
    for fl in flakes:
        dx = fl["sway"] * math.sin(tick * 0.08 + fl["phase"])
        canvas.move(fl["id"], dx, fl["speed"])
        bx1, by1, bx2, _ = canvas.bbox(fl["id"])
        if by1 > H:
            canvas.move(fl["id"], random.uniform(0, W) - (bx1 + bx2) / 2, -H - 12)

    root.after(FRAME_MS, animate)


# ---------- 드래그로 위치 이동 ----------
def start_drag(e):
    root._dx, root._dy = e.x, e.y


def drag(e):
    root.geometry(f"+{e.x_root - root._dx}+{e.y_root - root._dy}")


def end_drag(_e):
    save_settings(cx=root.winfo_x() + W // 2, bottom=root.winfo_y() + H)


canvas.bind("<Button-1>", start_drag)
canvas.bind("<B1-Motion>", drag)
canvas.bind("<ButtonRelease-1>", end_drag)

# ---------- 우클릭 메뉴 ----------
menu = tk.Menu(root, tearoff=0)
menu.add_command(label="다음 캐릭터 보기", command=next_character)
menu.add_command(label="캐릭터 추가...", command=add_characters)
menu.add_command(label="캐릭터 폴더 열기", command=open_folder)
interval_menu = tk.Menu(menu, tearoff=0)
for label, val in (("안 바뀜", 0), ("10분마다", 10), ("30분마다", 30), ("1시간마다", 60)):
    interval_menu.add_radiobutton(label=label, value=val, variable=rotate_min, command=on_rotate_change)
menu.add_cascade(label="캐릭터 바뀌는 간격", menu=interval_menu)
style_menu = tk.Menu(menu, tearoff=0)
for name in STYLES:
    style_menu.add_radiobutton(label=name, value=name, variable=style_name,
                               command=lambda: (save_settings(style=style_name.get()), draw()))
menu.add_cascade(label="말풍선 스타일", menu=style_menu)
menu.add_separator()
OFF_TIME_INDEX = 6
menu.add_command(label=f"퇴근 시간 설정... ({OFF_HOUR:02d}:{OFF_MIN:02d})", command=set_off_time)
menu.add_separator()
menu.add_command(label="종료", command=root.destroy)
canvas.bind("<Button-3>", lambda e: menu.tk_popup(e.x_root, e.y_root))

sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
cx = settings.get("cx", sw - 40 - W // 2)
bottom = settings.get("bottom", sh - 80)
# 모니터 여러 대 전체 영역 안으로만 맞춤 (왼쪽/위쪽 모니터는 좌표가 음수)
gsm = ctypes.windll.user32.GetSystemMetrics
vx, vy, vw, vh = gsm(76), gsm(77), gsm(78), gsm(79)
x = min(max(cx - W // 2, vx), vx + vw - W)
y = min(max(bottom - H, vy), vy + vh - H)
root.geometry(f"+{x}+{y}")

draw()
schedule_rotate()
animate()
root.mainloop()
