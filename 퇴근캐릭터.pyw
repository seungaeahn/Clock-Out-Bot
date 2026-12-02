import json
import math
import os
import random
import re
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

# 고해상도(배율 125%·150% 등) 화면에서 글씨가 흐리게 늘어나지 않도록 직접 선명하게 그림
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
except Exception:
    pass

root = tk.Tk()
S = root.winfo_fpixels("1i") / 96   # 화면 배율 (150%면 1.5). 픽셀 크기는 모두 여기에 곱함
MAX_SIZE = round(MAX_SIZE * S)
LW = round(2 * S)                    # 말풍선 테두리 두께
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
    target = min(MAX_SIZE, round(big * S))      # 화면 배율만큼 키우되 최대 크기까지
    if big != target:
        p, q = max(((p, q) for q in range(1, 11) for p in range(1, 2 * q + 1) if big * p / q <= target),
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
FLASH_DONE, FLASH_EMPTY = "업무일지 복사했어요!", "끝낸 일이 없어요"   # 잠깐 뜨는 말풍선
W = max(MAX_SIZE, first.width(),
        max(f.measure(t) for t in ("퇴근 9999분 전", FLASH_DONE, FLASH_EMPTY)) + round(64 * S))
TOP = 12                           # 말풍선 위 여백 (눈 지붕·전구·흔들림 공간)
style_name = tk.StringVar(value=settings.get("style") if settings.get("style") in STYLES else DEFAULT_STYLE)
H = round((TOP + BUBBLE_H + TAIL + 4) * S) + max(MAX_SIZE, ih)

canvas = tk.Canvas(root, width=W, height=H, bg=TRANSPARENT, highlightthickness=0)
canvas.pack()
char_item = canvas.create_image(W // 2, H, image=first, anchor="s")

flakes = []
for i in range(SNOW_COUNT):
    # 폰트 글자는 안티앨리어싱 때문에 테두리가 거뭇해져서, 선으로 직접 그린 눈송이 사용
    tag = f"flake{i}"
    cx, cy, s = random.uniform(0, W), random.uniform(0, H), random.choice([3, 3, 4]) * S
    color = random.choice(["#ffffff", "#d6eeff", "#a8d8ff"])
    for dx, dy in ((s, 0), (0, s), (s * 0.7, s * 0.7), (s * 0.7, -s * 0.7)):
        canvas.create_line(cx - dx, cy - dy, cx + dx + 1, cy + dy + (1 if dy >= 0 else -1),
                           fill=color, width=1, tags=tag)
    flakes.append({"id": tag, "speed": random.uniform(0.6, 1.6) * S,
                   "phase": random.uniform(0, 6.28), "sway": random.uniform(0.3, 0.9) * S})

todo_left = 0    # 메모지에서 아직 안 끝낸 할 일 개수 (말풍선 배지)
lights = []      # (canvas id, 켜진 색, 꺼진 색)
tick = 0
bob = 0.0        # 현재 말풍선 흔들림 오프셋
hop = []         # 캐릭터 바뀔 때 깡충 뛰는 움직임 (프레임별 이동량)


flash_text = None   # 잠깐 보여줄 말풍선 문구 (없으면 퇴근 시간)
flash_job = None


def flash(text, ms=3000):
    global flash_text, flash_job
    if flash_job:
        root.after_cancel(flash_job)

    def end():
        global flash_text, flash_job
        flash_text = flash_job = None
        draw()
    flash_text = text
    draw()
    flash_job = root.after(ms, end)


def message():
    if flash_text:
        return flash_text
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
    # 아래 좌표는 100% 배율 기준으로 계산하고, 마지막에 화면 배율(S)만큼 확대함
    tw = f.measure(text) / S + (52 if st["deco"] else 34)
    tail_len = 20 if st["tail"] == "round" else 8
    y1 = (H - ih) / S - 4 - tail_len - BUBBLE_H     # 캐릭터 머리 바로 위
    x1, x2, y2 = (W / S - tw) / 2, (W / S + tw) / 2, y1 + BUBBLE_H
    cx, cy = W / S / 2, (y1 + y2) / 2

    # 꼬리
    if st["tail"] == "round":                       # 동글동글 생각풍선 꼬리
        canvas.create_oval(cx - 6, y2 + 3, cx + 6, y2 + 13, fill=fill, outline=border, width=LW, tags=B)
        canvas.create_oval(cx - 3, y2 + 16, cx + 3, y2 + 21, fill=fill, outline=border, width=LW, tags=B)
    else:
        canvas.create_polygon(cx - 7, y2 - 2, cx + 7, y2 - 2, cx, y2 + tail_len,
                              fill=fill, outline=border, width=LW, tags=B)

    # 알약 모양 몸통
    r = BUBBLE_H / 2
    pts = []
    for a in range(90, 271, 15):
        t = math.radians(a)
        pts += [x1 + r + r * math.cos(t), cy - r * math.sin(t)]
    for a in range(270, 451, 15):
        t = math.radians(a)
        pts += [x2 - r + r * math.cos(t), cy - r * math.sin(t)]
    canvas.create_polygon(pts, fill=fill, outline=border, width=LW, tags=B)
    if st["tail"] != "round":
        canvas.create_line(cx - 5, y2, cx + 5, y2, fill=fill, width=LW * 2, tags=B)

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
    badge = todo_left > 0

    # 눈 쌓인 지붕
    if st["snowcap"]:
        n = max(2, int((x2 - x1 - 30) // 13))
        for i in range(n + 1):
            x = x1 + 15 + i * (x2 - x1 - 30) / n
            rr = 7 if i % 2 else 9
            canvas.create_oval(x - rr, y1 - rr + 3, x + rr, y1 + rr + 3, fill="white", outline="", tags=B)
        canvas.create_line(x1 + 10, y1 + 1, x2 - 10, y1 + 1, fill="white", width=LW * 2, tags=B)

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

    # 남은 할 일 개수 배지 (말풍선 오른쪽 위)
    if badge:
        bx, by, br = x2 - 4, y1 + 2, 9
        canvas.create_oval(bx - br, by - br, bx + br, by + br, fill=border, outline="white", width=LW, tags=B)
        canvas.create_text(bx, by, text=str(todo_left) if todo_left < 10 else "9+",
                           font=(FONT_FAMILY, 8, "bold"), fill="white", tags=B)

    canvas.scale(B, 0, 0, S, S)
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
        hop = [round(d * S) for d in (-4, -3, -2, -1, 0, 1, 2, 3, 4)]   # 깡충!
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
    new_bob = 2 * S * math.sin(tick * FRAME_MS / 400)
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
            canvas.move(fl["id"], random.uniform(0, W) - (bx1 + bx2) / 2, -H - 12 * S)

    root.after(FRAME_MS, animate)


# ---------- 메모지 (캐릭터 클릭하면 열림, 자동 저장) ----------
MEMO_FILE = os.path.join(HERE, "memo.txt")
MEMO_W, MEMO_H = round(240 * S), round(230 * S)
P = lambda n: round(n * S)   # 100% 기준 여백을 화면 배율에 맞춤

memo = tk.Toplevel(root)
memo.withdraw()
memo.overrideredirect(True)
memo.attributes("-topmost", True)
memo_head = tk.Frame(memo)
memo_head.pack(fill="x", padx=P(2), pady=(P(2), 0))
memo_title = tk.Label(memo_head, text="메모 · 자동 저장", font=(FONT_FAMILY, 10, "bold"), anchor="w")
memo_title.pack(side="left", padx=P(8), pady=P(4))
memo_close = tk.Label(memo_head, text="✕", font=(FONT_FAMILY, 10, "bold"), cursor="hand2")
memo_close.pack(side="right", padx=P(8))
memo_add = tk.Label(memo_head, text="＋ 할 일", font=(FONT_FAMILY, 9, "bold"), cursor="hand2")
memo_add.pack(side="right")
memo_text = tk.Text(memo, wrap="char", undo=True, relief="flat", bd=0, padx=P(10), pady=P(6),
                    font=(FONT_FAMILY, 10), width=1, height=1)
memo_text.pack(fill="both", expand=True, padx=P(2), pady=(0, P(2)))

# ---------- 할 일 체크리스트 ----------
#  메모에 "[ ] " 또는 "[] " 로 시작하면 ☐ 체크박스가 됨 ("[x] "는 ☑).
#  memo.txt에는 [ ] / [x] 로 저장해서 메모장으로 열어도 읽기 쉬움.
BOX_OFF, BOX_ON = "☐", "☑"
TYPED_TODO = re.compile(r"^(\s*)(?:[-*] )?\[([ xX]?)\] ")      # 입력하면 바로 체크박스로 바뀌는 형태
FILE_TODO = re.compile(r"^(\s*)\[([ xX]?)\] ?")                # memo.txt에 저장된 형태
SHOWN_TODO = re.compile(r"^(\s*)([☐☑]) ?")
memo_text.tag_configure("box", font=("Segoe UI Symbol", 11))
memo_text.tag_configure("done", overstrike=True, foreground="#a8a8a8")


def box_char(mark):
    return BOX_ON if mark.strip() else BOX_OFF


def file_to_memo(s):
    return "\n".join(FILE_TODO.sub(lambda m: m.group(1) + box_char(m.group(2)) + " ", ln)
                     for ln in s.split("\n"))


def memo_to_file(s):
    return "\n".join(SHOWN_TODO.sub(lambda m: m.group(1) + ("[x] " if m.group(2) == BOX_ON else "[ ] "), ln)
                     for ln in s.split("\n"))


def box_col(line):
    """체크박스 줄이면 ☐/☑ 위치(열), 아니면 None."""
    s = len(line) - len(line.lstrip())
    return s if line[s:s + 1] in (BOX_OFF, BOX_ON) else None


def refresh_todos():
    """입력한 [ ] 를 체크박스로 바꾸고, 완료 줄 취소선과 남은 개수를 갱신."""
    global todo_left
    memo_text.tag_remove("box", "1.0", "end")
    memo_text.tag_remove("done", "1.0", "end")
    total = done = 0
    last = int(memo_text.index("end-1c").split(".")[0])
    for i in range(1, last + 1):
        line = memo_text.get(f"{i}.0", f"{i}.end")
        m = TYPED_TODO.match(line)
        if m:
            s = len(m.group(1))
            memo_text.delete(f"{i}.{s}", f"{i}.{m.end()}")
            memo_text.insert(f"{i}.{s}", box_char(m.group(2)) + " ")
            line = memo_text.get(f"{i}.0", f"{i}.end")
        s = box_col(line)
        if s is None:
            continue
        total += 1
        memo_text.tag_add("box", f"{i}.{s}", f"{i}.{s + 1}")
        if line[s] == BOX_ON:
            done += 1
            memo_text.tag_add("done", f"{i}.{s + 2}", f"{i}.end")
    memo_title.config(text=f"할 일 {done}/{total}" if total else "메모 · 자동 저장")
    if total - done != todo_left:
        todo_left = total - done
        draw()


def toggle_line(index):
    """그 줄의 체크를 켜고 끄기. 체크박스가 없는 줄이면 체크박스를 붙임."""
    i = memo_text.index(index).split(".")[0]
    line = memo_text.get(f"{i}.0", f"{i}.end")
    s = box_col(line)
    if s is None:
        s = len(line) - len(line.lstrip())
        memo_text.insert(f"{i}.{s}", BOX_OFF + " ")
    else:
        checked = line[s] == BOX_OFF
        memo_text.delete(f"{i}.{s}")
        memo_text.insert(f"{i}.{s}", BOX_ON if checked else BOX_OFF)
        log_done(line[s + 1:].strip(), checked)


# ---------- 일일 업무 요약 ----------
#  체크한 할 일은 done_log.json에 날짜별로 기록 → "완료한 할 일 지우기"를 해도 요약에 남음
DONE_LOG = os.path.join(HERE, "done_log.json")


def load_done_log():
    try:
        with open(DONE_LOG, encoding="utf-8") as fp:
            return json.load(fp)
    except Exception:
        return {}


def log_done(text, checked):
    if not text:
        return
    log = load_done_log()
    day = datetime.now().strftime("%Y-%m-%d")
    items = log.setdefault(day, [])
    if checked and text not in items:
        items.append(text)
    elif not checked and text in items:
        items.remove(text)
    if not items:
        log.pop(day)
    try:
        with open(DONE_LOG, "w", encoding="utf-8") as fp:
            json.dump(log, fp, ensure_ascii=False, indent=2)
    except OSError:
        pass


def today_summary():
    """(오늘 날짜, 오늘 끝낸 일 목록, 남은 할 일 목록)"""
    now = datetime.now()
    done = load_done_log().get(now.strftime("%Y-%m-%d"), [])
    todo = []
    for line in memo_text.get("1.0", "end-1c").split("\n"):
        s = box_col(line)
        if s is not None and line[s] == BOX_OFF and line[s + 1:].strip():
            todo.append(line[s + 1:].strip())
    return now, done, todo


def day_label(now):
    return f"{now:%Y-%m-%d} ({'월화수목금토일'[now.weekday()]})"


def copy_summary():
    """오늘 끝낸 일 + 남은 할 일을 업무일지 형식으로 클립보드에 복사."""
    now, done, todo = today_summary()
    out = [f"[업무일지] {day_label(now)}", "", "■ 완료"]
    out += [f"- {t}" for t in done] or ["- 없음"]
    if todo:
        out += ["", "■ 진행 중 / 예정"] + [f"- {t}" for t in todo]
    root.clipboard_clear()
    root.clipboard_append("\n".join(out))
    flash(FLASH_DONE if done else FLASH_EMPTY)


def memo_click(e):
    memo.focus_force()
    index = memo_text.index(f"@{e.x},{e.y}")
    if "box" in memo_text.tag_names(index):          # ☐ 누르면 체크
        toggle_line(index)
        return "break"


def memo_return(_e):
    """할 일 줄에서 Enter → 다음 줄에도 ☐. 빈 ☐ 에서 Enter → 목록 끝내기."""
    line = memo_text.get("insert linestart", "insert lineend")
    s = box_col(line)
    if s is None or int(memo_text.index("insert").split(".")[1]) <= s:
        return
    if not line[s + 1:].strip():
        memo_text.delete("insert linestart", "insert lineend")
    else:
        memo_text.insert("insert", "\n" + line[:s] + BOX_OFF + " ")
        memo_text.see("insert")
    return "break"


def add_todo():
    """맨 아래에 새 ☐ 줄을 만들고 바로 입력할 수 있게 커서를 둠."""
    if not memo_open():
        open_memo()
    if memo_text.get("end-1c linestart", "end-1c").strip():
        memo_text.insert("end-1c", "\n")
    else:
        memo_text.delete("end-1c linestart", "end-1c")   # 마지막 빈 줄은 그대로 재사용
    memo_text.insert("end-1c", BOX_OFF + " ")
    memo_text.mark_set("insert", "end-1c")
    memo_text.see("insert")
    memo_text.focus_set()


def clear_done():
    last = int(memo_text.index("end-1c").split(".")[0])
    for i in range(last, 0, -1):                     # 아래에서부터 지워야 줄 번호가 안 밀림
        line = memo_text.get(f"{i}.0", f"{i}.end")
        s = box_col(line)
        if s is not None and line[s] == BOX_ON:
            if i < last:
                memo_text.delete(f"{i}.0", f"{i + 1}.0")
            else:                                    # 마지막 줄은 앞 줄바꿈까지 지워서 빈 줄이 안 남게
                memo_text.delete(f"{i - 1}.end" if i > 1 else "1.0", f"{i}.end")
                last -= 1
    save_memo()


try:
    with open(MEMO_FILE, encoding="utf-8") as fp:
        memo_text.insert("1.0", file_to_memo(fp.read()))
except OSError:
    pass
refresh_todos()
memo_text.edit_reset()
memo_text.edit_modified(False)


def style_memo():
    st = STYLES[style_name.get()]
    head = mix(st["border"], st["fill"], 0.75)
    memo.config(bg=st["border"])                      # 바깥 2px가 테두리 역할
    memo_head.config(bg=head)
    for w in (memo_title, memo_close, memo_add):
        w.config(bg=head, fg=st["text"])
    memo_text.config(bg=st["fill"], fg="#4a4a4a", insertbackground=st["border"],
                     selectbackground=head, selectforeground="#333333")
    memo_text.tag_configure("box", foreground=st["border"])
    memo_text.tag_raise("sel")


memo_job = None


def save_memo():
    global memo_job
    if memo_job:
        root.after_cancel(memo_job)
    memo_job = None
    try:
        with open(MEMO_FILE, "w", encoding="utf-8") as fp:
            fp.write(memo_to_file(memo_text.get("1.0", "end-1c")))
    except OSError:
        pass


def memo_changed(_e):
    global memo_job
    if memo_text.edit_modified():
        refresh_todos()
        memo_text.edit_modified(False)
        if memo_job:
            root.after_cancel(memo_job)
        memo_job = root.after(500, save_memo)      # 입력 멈추고 0.5초 뒤 저장


def place_memo():
    """캐릭터 왼쪽에 붙여서 띄우고, 공간이 없으면 오른쪽에. (캐릭터가 있는 모니터 안으로)"""
    x, y = root.winfo_x(), root.winfo_y()
    _, work = monitor_of(x, y, W, H)
    bx1, _, bx2, _ = canvas.bbox(char_item)
    mx = x + bx1 - MEMO_W - P(6)
    if mx < work[0]:
        mx = min(x + bx2 + P(6), work[2] - MEMO_W)
    my = min(max(y + H - MEMO_H, work[1]), work[3] - MEMO_H)
    memo.geometry(f"{MEMO_W}x{MEMO_H}+{mx}+{my}")


def memo_open():
    return memo.state() == "normal"


def open_memo():
    style_memo()
    place_memo()
    memo.deiconify()
    memo.lift()
    memo.focus_force()
    memo_text.focus_set()
    memo_text.see("end")


def close_memo():
    save_memo()
    memo.withdraw()


def toggle_memo():
    close_memo() if memo_open() else open_memo()


def memo_press(e):
    memo._dx, memo._dy = e.x_root - memo.winfo_x(), e.y_root - memo.winfo_y()


def memo_move(e):
    memo.geometry(f"+{e.x_root - memo._dx}+{e.y_root - memo._dy}")


memo_text.bind("<<Modified>>", memo_changed)
memo_text.bind("<Button-1>", memo_click)
memo_text.tag_bind("box", "<Enter>", lambda e: memo_text.config(cursor="hand2"))   # ☐ 위에선 손가락 커서
memo_text.tag_bind("box", "<Leave>", lambda e: memo_text.config(cursor="xterm"))
memo_text.bind("<Return>", memo_return)
memo_text.bind("<Control-Return>", lambda e: (toggle_line("insert"), "break")[1])
memo_text.bind("<Escape>", lambda e: close_memo())
for w in (memo_head, memo_title):                 # 제목줄 잡고 메모지만 따로 옮기기
    w.bind("<Button-1>", memo_press)
    w.bind("<B1-Motion>", memo_move)
memo_close.bind("<Button-1>", lambda e: close_memo())
memo_add.bind("<Button-1>", lambda e: add_todo())


def quit_app():
    save_memo()
    root.destroy()


# ---------- 드래그로 위치 이동 (안 움직이고 떼면 클릭 → 메모지) ----------
def start_drag(e):
    root._dx, root._dy = e.x, e.y
    root._press = (e.x_root, e.y_root)
    root._moved = False
    root._dragging = True


def drag(e):
    if not root._moved:
        if abs(e.x_root - root._press[0]) + abs(e.y_root - root._press[1]) < 5:
            return                                  # 살짝 떨린 건 클릭으로 봄
        root._moved = True
    ox, oy = root.winfo_x(), root.winfo_y()
    nx, ny = e.x_root - root._dx, e.y_root - root._dy
    root.geometry(f"+{nx}+{ny}")
    if memo_open():                                 # 메모지도 같이 따라옴
        memo.geometry(f"+{memo.winfo_x() + nx - ox}+{memo.winfo_y() + ny - oy}")


def end_drag(_e):
    root._dragging = False
    if not root._moved:
        toggle_memo()
        return
    save_settings(cx=root.winfo_x() + W // 2, bottom=root.winfo_y() + H, dpi_px=True)


canvas.bind("<Button-1>", start_drag)
canvas.bind("<B1-Motion>", drag)
canvas.bind("<ButtonRelease-1>", end_drag)


# ---------- 모니터 밖으로 나가지 않게 (듀얼 모니터 해제·해상도 변경 대비) ----------
class RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_ulong), ("rcMonitor", RECT), ("rcWork", RECT), ("dwFlags", ctypes.c_ulong)]


user32 = ctypes.windll.user32
user32.MonitorFromRect.restype = ctypes.c_void_p
user32.MonitorFromRect.argtypes = [ctypes.POINTER(RECT), ctypes.c_ulong]
user32.GetMonitorInfoW.argtypes = [ctypes.c_void_p, ctypes.POINTER(MONITORINFO)]


def monitor_of(x, y, w, h):
    """창과 가장 많이 겹치는(없으면 가장 가까운) 모니터의 (전체 영역, 작업표시줄 뺀 영역)."""
    mi = MONITORINFO()
    mi.cbSize = ctypes.sizeof(MONITORINFO)
    hmon = user32.MonitorFromRect(ctypes.byref(RECT(x, y, x + w, y + h)), 2)   # 2 = 가장 가까운 모니터
    user32.GetMonitorInfoW(hmon, ctypes.byref(mi))
    m, k = mi.rcMonitor, mi.rcWork
    return (m.left, m.top, m.right, m.bottom), (k.left, k.top, k.right, k.bottom)


def fit_on_screen(x, y, w, h):
    """모니터 안에 다 보이면 그대로, 삐져나가면 가장 가까운 모니터 안으로 옮긴 좌표."""
    mon, work = monitor_of(x, y, w, h)
    if mon[0] <= x and x + w <= mon[2] and mon[1] <= y and y + h <= mon[3]:
        return x, y
    return min(max(x, work[0]), work[2] - w), min(max(y, work[1]), work[3] - h)


def keep_on_screen():
    """2초마다 확인. 모니터를 빼서 화면 밖에 있으면 데려옴 (저장된 위치는 그대로 둬서
    모니터를 다시 꽂고 켜면 원래 자리로 감)."""
    if not root._dragging:
        x, y = root.winfo_x(), root.winfo_y()
        nx, ny = fit_on_screen(x, y, W, H)
        if (nx, ny) != (x, y):
            root.geometry(f"+{nx}+{ny}")
            if memo_open():
                place_memo()
        elif memo_open():
            mx, my = memo.winfo_x(), memo.winfo_y()
            if fit_on_screen(mx, my, MEMO_W, MEMO_H) != (mx, my):
                place_memo()
    root.after(2000, keep_on_screen)

# ---------- 우클릭 메뉴 ----------
menu = tk.Menu(root, tearoff=0)
menu.add_command(label="메모지 열기/닫기", command=toggle_memo)
menu.add_command(label="할 일 추가", command=add_todo)
menu.add_command(label="완료한 할 일 지우기", command=clear_done)
menu.add_command(label="오늘 업무일지 복사", command=copy_summary)
menu.add_separator()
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
                               command=lambda: (save_settings(style=style_name.get()), draw(), style_memo()))
menu.add_cascade(label="말풍선 스타일", menu=style_menu)
menu.add_separator()
menu.add_command(label=f"퇴근 시간 설정... ({OFF_HOUR:02d}:{OFF_MIN:02d})", command=set_off_time)
OFF_TIME_INDEX = menu.index("end")
menu.add_separator()
menu.add_command(label="종료", command=quit_app)
canvas.bind("<Button-3>", lambda e: menu.tk_popup(e.x_root, e.y_root))

sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
if "cx" in settings and not settings.get("dpi_px"):
    # 예전 버전은 배율 적용 전 좌표로 저장했으므로 한 번만 실제 픽셀 좌표로 바꿔 둠
    settings["cx"], settings["bottom"] = round(settings["cx"] * S), round(settings["bottom"] * S)
    save_settings(cx=settings["cx"], bottom=settings["bottom"], dpi_px=True)
cx = settings.get("cx", sw - round(40 * S) - W // 2)
bottom = settings.get("bottom", sh - round(80 * S))
root._dragging = False
x, y = fit_on_screen(cx - W // 2, bottom - H, W, H)
root.geometry(f"+{x}+{y}")

draw()
schedule_rotate()
animate()
keep_on_screen()
root.mainloop()
