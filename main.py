import os, json, glob, datetime, textwrap
from zoneinfo import ZoneInfo
from PIL import Image, ImageDraw, ImageFont, ImageFilter

SIZE = 1080
OUT = "output"
MODEL = os.environ.get("GEMINI_TEXT_MODEL", "")  # 留空 = 自動挑選

PROMPT = """你是一位擅長東方美學與生活美感的早安圖企劃。
今天是 {date}（{weekday}）。請依今天的日期與節氣，生成一組全新的早安問候語與無字風景畫面描述。
嚴格只輸出合法 JSON，欄位如下：
{{
  "greeting": "繁體中文早安短句（12～20字，溫暖真誠、適合壓在圖片留白處）",
  "caption": "繁體中文貼文配文（30～60字，適合發佈在 LINE 群組與 FB 粉專）",
  "image_prompt": "英文風景底圖生圖提示詞（描述清晨自然光影、山嵐、茶席或靜謐花草，畫面上方三分之一需是乾淨留白區以便加字，最後必須加上 no text, no watermark, no words）"
}}"""

WEEK = "一二三四五六日"


def pick_models(client):
    """向 Google 查詢可用的文字模型，依「新版優先、穩定版優先」排序。"""
    import re
    bad = ("image", "tts", "live", "audio", "embedding", "robotics", "computer", "veo", "imagen")
    found = []
    for m in client.models.list():
        name = m.name.replace("models/", "")
        acts = getattr(m, "supported_actions", None) or []
        if "generateContent" not in acts or "flash" not in name:
            continue
        if any(b in name for b in bad):
            continue
        v = re.search(r"gemini-(\d+(?:\.\d+)?)", name)
        ver = float(v.group(1)) if v else 0
        unstable = any(k in name for k in ("preview", "exp"))
        lite = "lite" in name
        found.append((unstable, -ver, lite, name))
    found.sort()
    names = [f[3] for f in found]
    print("可用模型（依嘗試順序）：", names)
    return names


def get_content():
    from google import genai
    from google.genai import types
    now = datetime.datetime.now(ZoneInfo("Asia/Taipei"))
    prompt = PROMPT.format(date=now.strftime("%Y年%m月%d日"), weekday="星期" + WEEK[now.weekday()])
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])

    candidates = [MODEL] if MODEL else []
    candidates += [n for n in pick_models(client) if n not in candidates]
    if not candidates:
        raise RuntimeError("這把金鑰找不到任何可用的文字模型")

    last = None
    for name in candidates[:6]:
        try:
            r = client.models.generate_content(
                model=name, contents=prompt,
                config=types.GenerateContentConfig(response_mime_type="application/json"))
            data = json.loads(r.text.strip())
            for k in ("greeting", "caption", "image_prompt"):
                assert data.get(k), f"缺少欄位 {k}"
            print("使用模型：", name)
            return data
        except Exception as e:
            last = e
            print(f"模型 {name} 失敗，換下一個：", str(e)[:200])
    raise last


def find_font(size):
    for p in ["/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc",
              "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"] + glob.glob("/usr/share/fonts/**/*CJK*.tt*", recursive=True):
        try:
            return ImageFont.truetype(p, size, index=3)  # index 3 = 繁體中文字形
        except Exception:
            continue
    raise RuntimeError("找不到中文字體")


def placeholder_background():
    """第一階段用的暫時底圖：晨光漸層。之後換成 AI 生成的風景圖。"""
    img = Image.new("RGB", (SIZE, SIZE))
    px = img.load()
    top, bot = (250, 238, 214), (150, 185, 170)
    for y in range(SIZE):
        t = y / (SIZE - 1)
        c = tuple(int(top[i] + (bot[i] - top[i]) * t) for i in range(3))
        for x in range(SIZE):
            px[x, y] = c
    return img


def overlay_text(img, text):
    img = img.convert("RGB").resize((SIZE, SIZE))
    font = find_font(76)
    per_line = 10
    lines = textwrap.wrap(text, per_line) or [text]
    line_h = 76 + 24
    y0 = int(SIZE * 0.14)
    shadow = Image.new("RGBA", img.size, (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    d = ImageDraw.Draw(img)
    for i, line in enumerate(lines):
        w = d.textlength(line, font=font)
        x, y = (SIZE - w) / 2, y0 + i * line_h
        sd.text((x + 3, y + 3), line, font=font, fill=(255, 255, 255, 170))
    shadow = shadow.filter(ImageFilter.GaussianBlur(2))
    img = Image.alpha_composite(img.convert("RGBA"), shadow).convert("RGB")
    d = ImageDraw.Draw(img)
    for i, line in enumerate(lines):
        w = d.textlength(line, font=font)
        d.text(((SIZE - w) / 2, y0 + i * line_h), line, font=font, fill=(45, 55, 50))
    return img


def main():
    os.makedirs(OUT, exist_ok=True)
    data = get_content()
    print(json.dumps(data, ensure_ascii=False, indent=2))
    img = overlay_text(placeholder_background(), data["greeting"])
    img.save(f"{OUT}/greeting.png")
    with open(f"{OUT}/caption.txt", "w", encoding="utf-8") as f:
        f.write(data["caption"])
    with open(f"{OUT}/content.json", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
