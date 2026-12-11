# 秘密をさがさないで！(My Little Secret) 한국어 패치 빌드 (중국어 번체 칸 → 한국어)
#   python tools/build.py [게임 폴더] [출력 폴더]
#     게임 폴더: 패치 전 원본 (기본값: Steam 기본 설치 경로). meta/game.json 의 해시와 맞아야 한다
#     출력 폴더: 게임 폴더에 덮어쓸 파일이 만들어진다 (기본값: dist/stage)
#   필요: Python 3.10+, UnityPy, Pillow
#
# 번역표(CSV) InGame/Ending/Thankyou의 TC 열, 각 씬 LocalizedTextView 의 traditionalChinese.text,
# 번체 라벨(繁體中文) TMP_Text m_Text, Texture2D 6장, 번체 자리 LocalizedImageView sprite PPtr 을 전부 바꾼다.
import csv, hashlib, io, json, os, struct, sys
from pathlib import Path

import UnityPy
from PIL import Image

sys.stdout.reconfigure(encoding="utf-8")

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
GAME = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(r"C:\Program Files (x86)\Steam\steamapps\common\秘密をさがさないで！")
OUT = Path(sys.argv[2]) if len(sys.argv) > 2 else REPO / "dist" / "stage"

DATA = GAME / "MyLittleSecret_Data"
O_DATA = OUT / "MyLittleSecret_Data"
O_DATA.mkdir(parents=True, exist_ok=True)

# 원본 확인 (이미 패치된 파일이나 다른 빌드면 중단)
meta = json.loads((REPO / "meta" / "game.json").read_text(encoding="utf-8"))
for f, h in meta["sha256"].items():
    p = GAME / f
    if not p.exists():
        sys.exit(f"원본 파일 없음: {f}")
    with open(p, "rb") as g:
        if hashlib.sha256(g.read()).hexdigest() != h:
            sys.exit(f"원본과 다른 파일: {f} (패치가 이미 적용됐거나 게임이 업데이트됨 — Steam 무결성 검증으로 원본을 받을 것)")

story_ko = json.loads((REPO / "translations" / "story.ko.json").read_text(encoding="utf-8"))
loc_ko = json.loads((REPO / "translations" / "loc.ko.json").read_text(encoding="utf-8"))
manual = json.loads((REPO / "translations" / "manual.ko.json").read_text(encoding="utf-8"))
jp2ko = {**loc_ko, **story_ko}  # story가 우선

# -----
# (1) CSV TextAsset 교체
# -----
def csv_escape(s: str) -> str:
    s = s.replace("\n", "\\n")
    if '"' in s:
        s = s.replace('"', '""')
    if any(c in s for c in [",", '"', "\n"]):
        s = '"' + s + '"'
    return s


def patch_csv(csv_text: str) -> str:
    rows = list(csv.reader(io.StringIO(csv_text.lstrip("\ufeff"))))
    header = rows[0]
    assert header == ["Key", "Description", "Standard", "EN", "SC", "TC"]
    out = [",".join(csv_escape(c) for c in header)]
    for r in rows[1:]:
        key, desc, std, en, sc, tc = r
        ko = jp2ko.get(std.replace("\\n", "\n"))
        out.append(",".join(csv_escape(c) for c in [key, desc, std, en, sc, ko or tc]))
    return "\n".join(out) + "\n"


def read_str(data: bytes, offset: int):
    length = struct.unpack("<i", data[offset:offset + 4])[0]
    offset += 4
    text = data[offset:offset + length].decode("utf-8")
    offset += length
    offset += (4 - (offset % 4)) % 4
    return text, offset


def encode_str(text: str) -> bytes:
    utf8 = text.encode("utf-8")
    out = struct.pack("<i", len(utf8)) + utf8
    out += b"\x00" * ((4 - (len(out) % 4)) % 4)
    return out


def find_ggm_fid(env):
    for cab in env.cabs.values():
        for i, ext in enumerate(getattr(cab, "externals", []) or []):
            name = getattr(ext, "name", None) or ""
            if name.endswith("globalgamemanagers.assets"):
                return i + 1
    return None


LOC_TEXT_VIEW_PID = 2384
LOC_IMG_VIEW_PID = 510

# resources.assets: CSV + 이미지 + 繁體中文 라벨 + 라이선스 아래쪽 Prefab
env_res = UnityPy.load(str(DATA / "resources.assets"))
ggm_fid = find_ggm_fid(env_res)
csv_names = {"InGame", "Ending", "Thankyou"}
image_tasks: dict[str, dict[int, Path]] = {}
image_dir = Path(os.environ.get("MLS_IMAGES") or (REPO / "images_patch"))
if image_dir.is_dir():
    for png in image_dir.glob("*.png"):
        # <name>__<src>_<pid>.png
        stem = png.stem
        try:
            name, rest = stem.rsplit("__", 1)
            src, pid = rest.rsplit("_", 1)
            pid = int(pid)
            image_tasks.setdefault(src, {})[pid] = png
        except Exception:
            print(f"[skip] {png.name}")
else:
    print("[이미지] images_patch/ 없음 — 그림 패치 생략")
csv_patched = img_patched = 0
for obj in env_res.objects:
    if obj.type.name == "TextAsset":
        data = obj.read()
        name = getattr(data, "m_Name", "") or ""
        if name in csv_names:
            script = data.m_Script
            if isinstance(script, (bytes, bytearray)):
                csv_text = script.decode("utf-8", "replace")
            else:
                csv_text = script or ""
            data.m_Script = patch_csv(csv_text)
            data.save()
            csv_patched += 1
    elif obj.type.name == "Texture2D":
        tasks = image_tasks.get("resources.assets", {})
        if obj.path_id in tasks:
            img = Image.open(tasks[obj.path_id])
            if img.mode != "RGBA":
                img = img.convert("RGBA")
            data = obj.read()
            data.image = img
            data.save()
            img_patched += 1
    elif obj.type.name == "MonoBehaviour":
        raw = bytearray(obj.get_raw_data())
        if len(raw) < 28: continue
        s_fid = struct.unpack("<i", bytes(raw[16:20]))[0]
        s_pid = struct.unpack("<q", bytes(raw[20:28]))[0]
        # 繁體中文 TMP_Text (pid=2870) — 라벨 교체
        if obj.path_id == 2870 and (s_fid == ggm_fid):
            idx = bytes(raw).find("繁體中文".encode("utf-8"))
            if idx > 4 and struct.unpack("<i", bytes(raw[idx-4:idx]))[0] == len("繁體中文".encode("utf-8")):
                old_total = 4 + len("繁體中文".encode("utf-8"))
                old_total += (4 - (old_total % 4)) % 4
                new_section = encode_str("한국어")
                new_raw = bytes(raw[:idx-4]) + new_section + bytes(raw[idx-4+old_total:])
                obj.set_raw_data(new_raw)
                print("  繁體中文 → 한국어 라벨 교체")

(O_DATA / "resources.assets").write_bytes(env_res.file.save(packer=None))
print(f"[CSV] {csv_patched}개 교체")
print(f"[이미지] resources.assets {img_patched}개 교체")

# sharedassets0.assets: 타이틀 로고 1장
env_sa0 = UnityPy.load(str(DATA / "sharedassets0.assets"))
sa0_patched = 0
for obj in env_sa0.objects:
    if obj.type.name != "Texture2D": continue
    tasks = image_tasks.get("sharedassets0.assets", {})
    if obj.path_id in tasks:
        img = Image.open(tasks[obj.path_id])
        if img.mode != "RGBA":
            img = img.convert("RGBA")
        data = obj.read()
        data.image = img
        data.save()
        sa0_patched += 1
(O_DATA / "sharedassets0.assets").write_bytes(env_sa0.file.save(packer=None))
print(f"[이미지] sharedassets0.assets {sa0_patched}개 교체")

# level0~4: LocalizedTextView·LocalizedImageView
level_total = 0
for fname in ("level0", "level1", "level2", "level3", "level4"):
    env = UnityPy.load(str(DATA / fname))
    ggm_fid = find_ggm_fid(env)
    txt_patched = img_view_patched = 0
    for obj in env.objects:
        if obj.type.name != "MonoBehaviour": continue
        raw = bytearray(obj.get_raw_data())
        if len(raw) < 28: continue
        s_fid = struct.unpack("<i", bytes(raw[16:20]))[0]
        s_pid = struct.unpack("<q", bytes(raw[20:28]))[0]
        # LocalizedTextView — tc.text 교체
        if s_fid == ggm_fid and s_pid == LOC_TEXT_VIEW_PID:
            try:
                off = 28
                _name, off = read_str(bytes(raw), off)
                off += 12
                jp_text, off = read_str(bytes(raw), off)
                off += 160
                en_text, off = read_str(bytes(raw), off)
                off += 160
                sc_text, off = read_str(bytes(raw), off)
                off += 160
                tc_start = off
                tc_text, tc_end = read_str(bytes(raw), off)
                off = tc_end + 160
                if off != len(raw):
                    continue
            except Exception:
                continue
            ko = jp2ko.get(jp_text) or manual.get(tc_text) or manual.get(jp_text)
            if ko and ko != tc_text:
                new_raw = bytes(raw[:tc_start]) + encode_str(ko) + bytes(raw[tc_end:])
                obj.set_raw_data(new_raw)
                txt_patched += 1
        # LocalizedImageView — tc sprite PPtr ← jp sprite PPtr (타이틀 로고만)
        # level0 pid=318: 타이틀 로고. JP sprite(sharedassets0 pid=58)를 한국어로 교체 완료이므로 TC가 그걸 재사용.
        # level1 pid=1247: 획득 라벨 syouko. TC sprite가 참조하는 tc_syouko Texture를 한국어로 교체 완료이므로 TC 자리 그대로 둠.
        elif s_fid == ggm_fid and s_pid == LOC_IMG_VIEW_PID and fname == "level0":
            if len(raw) != 364: continue
            jp_pptr = bytes(raw[44:56])
            if bytes(raw[284:296]) != jp_pptr:
                new_raw = bytes(raw[:284]) + jp_pptr + bytes(raw[296:])
                obj.set_raw_data(new_raw)
                img_view_patched += 1
    if txt_patched or img_view_patched:
        (O_DATA / fname).write_bytes(env.file.save(packer=None))
        print(f"[{fname}] 텍스트 {txt_patched}개, 이미지뷰 {img_view_patched}개 교체")
        level_total += txt_patched + img_view_patched

print(f"\n빌드 완료 → {O_DATA}")
