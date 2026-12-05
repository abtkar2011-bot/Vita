# -*- coding: utf-8 -*-
"""
فَطِن — مساعدك الدراسي الذكي 🧬
تطبيق Streamlit عربي (RTL) بتصميم داكن، مدعوم بـ Gemini API عبر REST مع بث مباشر للإجابات.

التشغيل محلياً:
    pip install -r requirements.txt
    streamlit run app.py

مفتاح الـ API اختياري ويُقرأ تلقائياً من إعدادات الخادم:
    .streamlit/secrets.toml  (أو Settings → Secrets على Streamlit Cloud)
    GEMINI_API_KEY = "..."

بدون مفتاح يعمل التطبيق بخدمة ذكاء اصطناعي مجانية (Pollinations)،
وإذا كانت مشغولة يرد فَطِن بإجابات محلية جاهزة حتى لا يتوقف العرض.
"""

import base64
import hashlib
import html
import inspect
import io
import json
import math
import os
import random
import re
import shutil
import subprocess
import tempfile
import time
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter
from datetime import date, datetime, timedelta
from itertools import combinations

import pandas as pd
import requests
import streamlit as st
import streamlit.components.v1 as components
from PIL import Image, ImageOps

try:
    from pypdf import PdfReader
except ImportError:  # pragma: no cover
    PdfReader = None

try:  # لرسم صفحات PDF المصوّرة كصور قبل قراءتها بالـ OCR
    import pypdfium2 as pdfium
except ImportError:  # pragma: no cover
    pdfium = None


# ==================================================================
# الإعدادات العامة
# ==================================================================
APP_NAME = "فَطِن"
DEFAULT_MODEL = "gemini-3.8-flash"
# نماذج احتياطية تُجرَّب تلقائياً إذا لم يكن النموذج الأساسي متاحاً (خطأ 404)
FALLBACK_MODELS = ["gemini-flash-latest", "gemini-2.5-flash"]
API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"
MAX_DOC_CHARS = 120_000
MAX_HISTORY_TURNS = 40

# خدمة ذكاء اصطناعي مجانية بدون مفتاح (تُستخدم عند غياب مفتاح Gemini)
# حدّها المجاني: رد واحد كل 30 ثانية تقريباً لكل عنوان IP
FREE_API_URL = "https://text.pollinations.ai/openai"
FREE_MODEL = "openai"
FREE_MAX_DOC_CHARS = 20_000
FREE_MAX_WAIT = 40

SYSTEM_INSTRUCTION = (
    "أنت فَطِن، مساعد دراسي ذكي وودود صُمّم لمساعدة الطلاب. "
    "عرّف نفسك دائماً باسم فَطِن عندما تُسأل عن اسمك أو هويتك أو من أنت، ولا تقدّم نفسك باسم آخر، "
    "واكتب اسمك دائماً بالعربية مع التشكيل هكذا: فَطِن. "
    "أجب باللغة العربية الفصحى المبسّطة ما لم يطلب المستخدم لغة أخرى. "
    "نظّم إجاباتك بعناوين ونقاط واضحة عند الحاجة، واشرح المفاهيم خطوة بخطوة مع أمثلة، "
    "وشجّع الطالب على الفهم العميق بدلاً من الحفظ. "
    "اكتب المعادلات بصيغة بسيطة مثل F = m × a أو بين علامتي $ ولا تستخدم \\( \\) أو \\[ \\]."
)

NOTEBOOK_SYSTEM = (
    "أنت فَطِن، مساعد مذاكرة ذكي متخصص في تحليل المستندات الدراسية. "
    "اعتمد على محتوى المستند المرفق فقط ولا تخترع معلومات غير موجودة فيه. "
    "قد يكون النص مستخرجاً بالقراءة الضوئية من صور أو شرائح عرض، فصحّح الأخطاء الإملائية البسيطة "
    "وتجاهل النصوص العشوائية مثل Lorem ipsum أو Keyword. "
    "اكتب باللغة العربية الفصحى بأسلوب منظم وواضح باستخدام تنسيق Markdown."
)

ASK_SYSTEM = (
    "أنت فَطِن، مساعد ذكي يجيب عن أسئلة المستخدم عن ملف رفعه. "
    "اعتمد فقط على مقاطع الملف المرفقة، ولا تخترع معلومات غير موجودة فيها. "
    "بعد كل معلومة اذكر مصدرها بين قوسين باسم المقطع كما هو مكتوب، مثل (صفحة 3) أو (الشريحة 2). "
    "إذا لم تجد الإجابة في المقاطع فقل بوضوح إن الملف لا يذكر ذلك. "
    "أجب بإيجاز ووضوح بلغة السؤال، واستخدم نقاطاً عند الحاجة."
)

SLIDES_SYSTEM = (
    "أنت فَطِن، مصمم عروض تقديمية محترف يحوّل المستندات إلى شرائح واضحة ومركّزة. "
    "اعتمد على محتوى المستند فقط واكتب بلغته. "
    "أعد دائماً JSON صالحاً فقط دون أي نص أو تنسيق إضافي."
)

MINUTES_SYSTEM = (
    "أنت فَطِن، مساعد ذكي يكتب محاضر الاجتماعات بدقة ووضوح. "
    "اعتمد على الملاحظات أو نص التسجيل المرفق فقط، ولا تخترع قرارات أو مهام أو أسماء غير موجودة. "
    "أعد دائماً JSON صالحاً فقط دون أي نص أو تنسيق إضافي."
)

TRANSCRIBE_SYSTEM = "أنت فَطِن، تكتب نص التسجيلات الصوتية بدقة كما قيلت."
TRANSCRIBE_PROMPT = (
    "اكتب نص هذا التسجيل الصوتي كاملاً كما قيل وبلغته الأصلية، دون تلخيص أو إضافة. "
    "إذا تعدد المتحدثون وعُرفت أسماؤهم فاكتب اسم المتحدث قبل كلامه."
)

NO_KEY_MSG = (
    "لم يتم ضبط مفتاح Gemini API على الخادم. أضف السطر التالي إلى ملف "
    "`.streamlit/secrets.toml` (أو إلى Secrets في Streamlit Cloud):\n\n"
    '```toml\nGEMINI_API_KEY = "YOUR_API_KEY"\n```'
)

PAGES = {
    "chat": "💬 الدردشة الذكية",
    "board": "🎨 السبورة التفاعلية",
    "sheets": "📊 منشئ الجداول",
    "notebook": "📚 مساعد المستندات",
    "meeting": "📝 محضر الاجتماع",
    "profile": "👤 الملف الشخصي والإنتاجية",
}

AVATARS = ["🎓", "🧠", "🦉", "🚀", "📚", "🌟", "🧬", "🎯", "🦊", "🐱", "🌸", "🦁"]
ASSISTANT_AVATAR = "✨"

CHAT_SUGGESTIONS = [
    ("🧠", "اشرح لي قانون نيوتن الثاني بمثال من الحياة اليومية"),
    ("📅", "ساعدني في وضع خطة مذاكرة لأسبوع الاختبارات"),
    ("✍️", "كيف أكتب مقالاً علمياً قوياً ومنظماً؟"),
    ("🔢", "حلّ معي معادلة تربيعية خطوة بخطوة"),
]

# ---------------- الجداول ----------------
COL_SUBJECT = "المادة"
COL_TASK = "الموضوع / المهمة"
COL_DAY = "اليوم"
COL_DATE = "التاريخ"
COL_HOURS = "المدة (ساعة)"
COL_PRIORITY = "الأولوية"
COL_DONE = "تم الإنجاز"
SHEET_COLUMNS = [COL_SUBJECT, COL_TASK, COL_DAY, COL_DATE, COL_HOURS, COL_PRIORITY, COL_DONE]
WEEKDAY_AR = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"]
PRIORITIES = ["🔴 عالية", "🟡 متوسطة", "🟢 منخفضة"]

# ---------------- المستندات ----------------
NOTEBOOK_TASKS = {
    "summary": {
        "label": "📝 ملخص تنفيذي",
        "title": "الملخص التنفيذي",
        "desc": "نظرة عامة، أهم النقاط، والمفاهيم الأساسية",
    },
    "quiz": {
        "label": "❓ اختبار سريع",
        "title": "الاختبار السريع وأسئلة المذاكرة",
        "desc": "أسئلة اختيار من متعدد مع مفتاح الإجابات",
    },
    "mindmap": {
        "label": "🗺️ خريطة مفاهيمية",
        "title": "الخريطة المفاهيمية",
        "desc": "شجرة هرمية للأفكار والعلاقات بينها",
    },
    "slides": {
        "label": "🖥️ عرض تقديمي",
        "title": "العرض التقديمي",
        "desc": "شرائح جاهزة من الملف، وتنزّلها PowerPoint",
    },
}

# ---------------- المؤقت ----------------
POMO_MODES = {
    "focus": {"label": "🎯 تركيز", "minutes": 25, "color": "#8b5cf6"},
    "short": {"label": "☕ استراحة قصيرة", "minutes": 5, "color": "#22c55e"},
    "long": {"label": "🌿 استراحة طويلة", "minutes": 15, "color": "#06b6d4"},
}
DAILY_POMO_GOAL = 4

LEVELS = [(0, "🌱 مبتدئ"), (80, "📘 مجتهد"), (220, "🚀 متفوّق"), (450, "🏆 أسطورة المذاكرة")]


# ==================================================================
# التصميم (CSS)
# ==================================================================
CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Tajawal:wght@400;500;700;800&display=swap');

:root {
  --bg: #0f172a;
  --card: #1e293b;
  --card-soft: #172135;
  --sidebar: #0b1222;
  --border: #334155;
  --border-soft: rgba(148, 163, 184, .18);
  --text: #e2e8f0;
  --muted: #94a3b8;
  --faint: #64748b;
  --accent: #8b5cf6;
  --accent-2: #06b6d4;
  --accent-soft: rgba(139, 92, 246, .16);
}

/* ---------- الخط والاتجاه ---------- */
html, body, .stApp, .stApp button, .stApp input, .stApp textarea, .stApp select,
[data-testid="stMarkdownContainer"], [data-testid="stSidebar"], [data-testid="stToast"] {
  font-family: 'Tajawal', 'Segoe UI', Tahoma, sans-serif;
}
.stApp { background: var(--bg); color: var(--text); direction: rtl; }
[data-testid="stHeader"] { background: transparent; }
[data-testid="stAppDeployButton"], [data-testid="stDecoration"], footer { display: none !important; }
.block-container, [data-testid="stMainBlockContainer"] {
  padding-top: 2.2rem; padding-bottom: 4rem; max-width: 1240px;
}
[data-testid="stMarkdownContainer"] { text-align: right; }
[data-testid="stMarkdownContainer"] ul, [data-testid="stMarkdownContainer"] ol {
  padding-right: 1.4rem; padding-left: 0;
}
[data-testid="stMarkdownContainer"] pre, [data-testid="stMarkdownContainer"] code, .stCode {
  direction: ltr; text-align: left; unicode-bidi: isolate;
}
[data-testid="stMarkdownContainer"] table { direction: rtl; }
[data-testid="stWidgetLabel"] { text-align: right; }
[data-testid="stHeaderActionElements"] { display: none !important; }
/* عناصر تعتمد على اتجاه LTR داخلياً */
.stSlider > div, iframe, [data-testid="stDataFrame"], [data-testid="stDataFrameResizable"] { direction: ltr; }
.stSlider [data-testid="stWidgetLabel"] { direction: rtl; }

/* ---------- الشريط الجانبي ---------- */
[data-testid="stSidebar"] {
  background: var(--sidebar) !important;
  border-left: 1px solid var(--border);
  border-right: 1px solid var(--border);
  box-shadow: 0 0 40px rgba(0, 0, 0, .35);
}
[data-testid="stSidebar"] > div, [data-testid="stSidebarContent"] { background: var(--sidebar) !important; }
/* الشريط على اليمين (RTL): عند الطيّ نخفيه بدلاً من إزاحته فوق المحتوى */
[data-testid="stSidebar"][aria-expanded="false"] { transform: none !important; visibility: hidden; }
[data-testid="stSidebar"] div[role="radiogroup"] { gap: .35rem; width: 100%; }
[data-testid="stSidebar"] div[role="radiogroup"] > label {
  width: 100%; margin: 0; padding: .7rem .85rem; border-radius: 12px;
  border: 1px solid transparent; background: transparent; transition: all .15s ease; cursor: pointer;
}
[data-testid="stSidebar"] div[role="radiogroup"] > label:hover {
  background: rgba(139, 92, 246, .08); border-color: var(--border);
}
[data-testid="stSidebar"] div[role="radiogroup"] > label:has(input:checked) {
  background: linear-gradient(90deg, rgba(139, 92, 246, .26), rgba(6, 182, 212, .12));
  border-color: rgba(139, 92, 246, .6);
}
[data-testid="stSidebar"] div[role="radiogroup"] > label > div:first-child { display: none; }
[data-testid="stSidebar"] div[role="radiogroup"] > label p { font-size: 1rem; font-weight: 600; }

/* ---------- الأزرار ---------- */
[data-testid="stElementContainer"]:has(> .stButton),
[data-testid="stElementContainer"]:has(> .stDownloadButton),
[data-testid="stElementContainer"]:has(> .stFormSubmitButton),
.stButton, .stDownloadButton, .stFormSubmitButton { width: 100% !important; }
.stButton > button, .stDownloadButton > button, .stFormSubmitButton > button {
  width: 100%; min-height: 2.65rem; border-radius: 12px; font-weight: 700;
  padding-left: .6rem; padding-right: .6rem; line-height: 1.5; height: auto;
  border: 1px solid var(--border); background: var(--card); color: var(--text);
  transition: all .15s ease;
}
.stButton > button:hover, .stDownloadButton > button:hover, .stFormSubmitButton > button:hover {
  border-color: var(--accent); color: #fff; transform: translateY(-1px);
}
.stButton > button[kind="primary"], .stDownloadButton > button[kind="primary"],
.stFormSubmitButton > button[kind="primaryFormSubmit"],
button[data-testid="stBaseButton-primary"], button[data-testid="stBaseButton-primaryFormSubmit"] {
  background: linear-gradient(135deg, #8b5cf6, #6366f1); border: none; color: #fff;
  box-shadow: 0 6px 18px rgba(99, 102, 241, .28);
}

/* ---------- الحقول والعناصر ---------- */
[data-baseweb="input"], [data-baseweb="textarea"], [data-baseweb="select"] > div, [data-baseweb="base-input"] {
  border-radius: 12px !important;
}
[data-baseweb="input"], [data-baseweb="textarea"], [data-baseweb="select"] > div {
  background: var(--bg) !important; border: 1px solid var(--border) !important;
}
[data-baseweb="input"]:focus-within, [data-baseweb="textarea"]:focus-within { border-color: var(--accent) !important; }
[data-testid="stForm"] {
  background: var(--card); border: 1px solid var(--border-soft); border-radius: 20px; padding: 1.4rem;
}
[data-testid="stExpander"] details {
  background: var(--card); border: 1px solid var(--border-soft); border-radius: 16px;
}
[data-testid="stExpander"] summary:hover { color: #c4b5fd; }
[data-testid="stFileUploaderDropzone"] {
  background: var(--card-soft); border: 2px dashed #475569; border-radius: 16px;
}
/* أسماء الملفات العربية تُعرض بترتيبها الصحيح (الاسم ثم .pdf) */
[data-testid="stFileUploaderFileName"] { direction: ltr; unicode-bidi: isolate; text-align: right; }
[data-testid="stFileUploaderFile"] small { margin-inline-start: .5rem; }
/* تعريب نصوص أداة رفع الملفات */
[data-testid="stFileUploaderDropzoneInstructions"] > div > span { display: none; }
[data-testid="stFileUploaderDropzoneInstructions"] > div::before {
  content: "اسحب الملف وأفلته هنا"; display: block; font-weight: 700; color: var(--text);
}
[data-testid="stFileUploaderDropzoneInstructions"] > div::after {
  content: "أو اضغط زر التصفّح لاختيار ملف من جهازك"; display: block; font-size: .82rem; color: var(--muted);
}
[data-testid="stFileUploaderDropzone"] button { font-size: 0 !important; }
[data-testid="stFileUploaderDropzone"] button::after { content: "تصفّح الملفات"; font-size: .9rem; }
[data-testid="stVerticalBlockBorderWrapper"]:has(> div > [data-testid="stVerticalBlock"]) { border-radius: 18px; }
.stTabs [data-baseweb="tab-list"] { gap: .4rem; }
.stTabs [data-baseweb="tab"] { border-radius: 10px 10px 0 0; padding: .4rem 1rem; }
[data-testid="stAlert"] { border-radius: 14px; }
div[role="radiogroup"] { gap: .3rem .6rem; }
[data-testid="stProgress"] > div > div > div > div { background: linear-gradient(90deg, #8b5cf6, #06b6d4); }

/* ---------- الدردشة ---------- */
[data-testid="stChatMessage"] {
  background: var(--card); border: 1px solid var(--border-soft); border-radius: 18px;
  padding: 1rem 1.15rem; margin-bottom: .7rem;
}
[data-testid="stChatMessage"] [data-testid="stMarkdownContainer"] { line-height: 1.9; }
[data-testid="stBottom"] > div, [data-testid="stBottomBlockContainer"] { background: var(--bg); }
[data-testid="stChatInput"] { border-radius: 16px; }
[data-testid="stChatInput"] textarea { direction: rtl; text-align: right; }

/* ---------- مكونات فَطِن ---------- */
.vita-hero {
  display: flex; align-items: center; gap: 1.1rem; padding: 1.3rem 1.5rem; margin-bottom: 1.4rem;
  background: linear-gradient(135deg, rgba(139, 92, 246, .20), rgba(6, 182, 212, .08)), var(--card);
  border: 1px solid var(--border-soft); border-radius: 22px;
}
.vita-hero-icon {
  width: 60px; height: 60px; flex-shrink: 0; border-radius: 18px; display: grid; place-items: center;
  font-size: 1.9rem; background: rgba(15, 23, 42, .6); border: 1px solid var(--border-soft);
}
.vita-hero-tag {
  display: inline-block; direction: ltr; font-size: .74rem; font-weight: 700; letter-spacing: .04em;
  color: #c4b5fd; background: var(--accent-soft); padding: .12rem .65rem; border-radius: 999px; margin-bottom: .3rem;
}
.vita-hero-title { font-size: 1.75rem; font-weight: 800; color: #f8fafc; line-height: 1.35; }
.vita-hero-sub { color: var(--muted); font-size: .98rem; margin-top: .1rem; }

.vita-card {
  background: var(--card); border: 1px solid var(--border-soft); border-radius: 18px;
  padding: 1.1rem 1.25rem; margin-bottom: 1rem;
}
.vita-section {
  display: flex; align-items: center; gap: .5rem; font-size: 1.12rem; font-weight: 800;
  color: #f1f5f9; margin: .3rem 0 .8rem;
}
.vita-muted { color: var(--muted); }
.vita-chips { display: flex; flex-wrap: wrap; gap: .45rem; align-items: center; }
.vita-chip {
  display: inline-flex; align-items: center; gap: .4rem; background: var(--card);
  border: 1px solid var(--border-soft); border-radius: 999px; padding: .28rem .8rem;
  font-size: .85rem; color: #cbd5e1;
}
.vita-dot { width: 8px; height: 8px; border-radius: 50%; display: inline-block; }
.vita-ltr { direction: ltr; unicode-bidi: isolate; }

/* إحصائيات */
.vita-stats { display: grid; grid-template-columns: repeat(auto-fit, minmax(165px, 1fr)); gap: .8rem; margin: .2rem 0 1.3rem; }
.vita-stat { background: var(--card); border: 1px solid var(--border-soft); border-radius: 16px; padding: 1rem 1.1rem; }
.vita-stat-icon {
  width: 40px; height: 40px; border-radius: 12px; display: grid; place-items: center; font-size: 1.25rem;
  background: rgba(148, 163, 184, .10);
}
.vita-stat-value { font-size: 1.85rem; font-weight: 800; color: #f8fafc; margin-top: .6rem; line-height: 1.1; }
.vita-stat-label { color: var(--muted); font-size: .9rem; margin-top: .25rem; }

/* الشريط الجانبي */
.vita-brand { display: flex; align-items: center; gap: .75rem; padding: .1rem .1rem 1rem; margin-bottom: 1rem; border-bottom: 1px solid var(--border); }
.vita-logo {
  width: 46px; height: 46px; border-radius: 14px; display: grid; place-items: center; flex-shrink: 0;
  background: linear-gradient(135deg, #8b5cf6, #06b6d4); color: #fff; font-weight: 800; font-size: 1.45rem;
  box-shadow: 0 8px 24px rgba(139, 92, 246, .35);
}
.vita-brand-name { font-size: 1.5rem; font-weight: 800; color: #f8fafc; line-height: 1.1; }
.vita-brand-sub { font-size: .8rem; color: var(--muted); }
.vita-user {
  display: flex; align-items: center; gap: .7rem; padding: .7rem; margin-bottom: 1rem;
  background: var(--card); border: 1px solid var(--border-soft); border-radius: 14px;
}
.vita-avatar {
  border-radius: 50%; display: grid; place-items: center; flex-shrink: 0; object-fit: cover;
  background: linear-gradient(135deg, #312e81, #0e7490); border: 2px solid rgba(255, 255, 255, .14);
}
.vita-user-name { font-weight: 700; color: #f1f5f9; line-height: 1.3; }
.vita-user-handle { font-size: .8rem; color: var(--muted); }
.vita-side-label { font-size: .76rem; color: var(--faint); font-weight: 700; margin: .2rem .3rem .5rem; }
.vita-mini-stats { display: grid; grid-template-columns: repeat(3, 1fr); gap: .45rem; margin: 1.1rem 0 .8rem; }
.vita-mini { background: var(--card); border: 1px solid var(--border-soft); border-radius: 12px; padding: .55rem .3rem; text-align: center; }
.vita-mini b { display: block; font-size: 1.15rem; color: #f8fafc; }
.vita-mini span { font-size: .72rem; color: var(--muted); }
.vita-status {
  font-size: .83rem; color: #cbd5e1; background: var(--card); border: 1px solid var(--border-soft);
  border-radius: 12px; padding: .55rem .75rem; margin-bottom: .8rem; line-height: 1.7;
}
.vita-side-footer { text-align: center; font-size: .75rem; color: var(--faint); margin-top: 1rem; }

/* صفحة الدخول */
.vita-login-brand { text-align: center; margin: 2vh 0 1.3rem; }
.vita-login-logo {
  width: 78px; height: 78px; margin: 0 auto .8rem; border-radius: 24px; display: grid; place-items: center;
  background: linear-gradient(135deg, #8b5cf6, #06b6d4); color: #fff; font-size: 2.3rem; font-weight: 800;
  box-shadow: 0 14px 40px rgba(139, 92, 246, .4);
}
.vita-login-title {
  font-size: 2.6rem; font-weight: 800; line-height: 1.2;
  background: linear-gradient(135deg, #c4b5fd, #67e8f9); -webkit-background-clip: text; background-clip: text; color: transparent;
}
.vita-login-sub { color: var(--muted); font-size: 1.02rem; }
.vita-or { display: flex; align-items: center; gap: .8rem; color: var(--faint); margin: 1rem 0; font-size: .85rem; }
.vita-or::before, .vita-or::after { content: ""; flex: 1; height: 1px; background: var(--border); }
.vita-features { display: grid; grid-template-columns: repeat(auto-fit, minmax(92px, 1fr)); gap: .5rem; margin-top: 1.4rem; }
.vita-feature {
  background: var(--card); border: 1px solid var(--border-soft); border-radius: 14px;
  padding: .75rem .35rem; text-align: center; font-size: .78rem; color: var(--muted);
}
.vita-feature div { font-size: 1.45rem; margin-bottom: .25rem; }
.vita-note { text-align: center; color: var(--faint); font-size: .8rem; margin-top: 1rem; }

/* الدردشة - ترحيب */
.vita-welcome { text-align: center; padding: 1.6rem 1rem .6rem; }
.vita-welcome .vita-login-logo { width: 64px; height: 64px; font-size: 1.9rem; border-radius: 20px; }
/* الشعار كصورة: مصباح فَطِن */
.vita-logo.has-img, .vita-login-logo.has-img {
  background: none; padding: 0; overflow: hidden; box-shadow: 0 10px 28px rgba(23, 103, 218, .30);
}
.vita-logo.has-img img, .vita-login-logo.has-img img { width: 100%; height: 100%; display: block; }
.vita-login-art {
  display: block; width: 150px; height: 150px; margin: 0 auto 1rem;
  filter: drop-shadow(0 14px 34px rgba(23, 103, 218, .38));
}
.vita-welcome-title { font-size: 1.5rem; font-weight: 800; color: #f8fafc; }
.vita-welcome-sub { color: var(--muted); margin-top: .3rem; }

/* الملف الشخصي */
.vita-profile { background: var(--card); border: 1px solid var(--border-soft); border-radius: 22px; overflow: hidden; margin-bottom: 1.2rem; }
.vita-cover {
  height: 140px;
  background:
    radial-gradient(circle at 15% 30%, rgba(6, 182, 212, .55), transparent 45%),
    radial-gradient(circle at 85% 10%, rgba(139, 92, 246, .75), transparent 50%),
    linear-gradient(135deg, #1e1b4b, #0f172a);
}
.vita-profile-body { display: flex; gap: 1.3rem; padding: 0 1.6rem 1.5rem; flex-wrap: wrap; align-items: flex-start; }
.vita-profile-avatar { margin-top: -54px; }
.vita-profile-avatar .vita-avatar { border: 4px solid var(--card); box-shadow: 0 10px 30px rgba(0, 0, 0, .4); }
.vita-profile-info { flex: 1; min-width: 240px; padding-top: .9rem; }
.vita-profile-name { font-size: 1.65rem; font-weight: 800; color: #f8fafc; line-height: 1.3; }
.vita-profile-handle { color: var(--muted); font-size: .92rem; }
.vita-bio { color: #cbd5e1; margin-top: .6rem; line-height: 1.85; white-space: pre-wrap; }
.vita-profile-meta { display: flex; gap: .45rem; flex-wrap: wrap; margin-top: .8rem; }
.vita-level { min-width: 220px; padding-top: 1rem; }
.vita-badge {
  display: inline-block; padding: .35rem .9rem; border-radius: 999px; font-weight: 700; color: #fff;
  background: linear-gradient(135deg, #8b5cf6, #06b6d4);
}
.vita-bar { height: 8px; background: #0f172a; border-radius: 999px; overflow: hidden; margin-top: .55rem; }
.vita-bar span { display: block; height: 100%; border-radius: 999px; background: linear-gradient(90deg, #8b5cf6, #06b6d4); }
.vita-level small { color: var(--muted); display: block; margin-top: .35rem; }

/* سجل النشاط */
.vita-tl-item { display: flex; gap: .7rem; align-items: flex-start; padding: .55rem .1rem; border-bottom: 1px dashed rgba(148, 163, 184, .15); }
.vita-tl-item:last-child { border-bottom: none; }
.vita-tl-icon { width: 34px; height: 34px; border-radius: 10px; flex-shrink: 0; display: grid; place-items: center; background: rgba(148, 163, 184, .10); }
.vita-tl-text { color: #e2e8f0; font-size: .93rem; line-height: 1.5; }
.vita-tl-time { color: var(--faint); font-size: .78rem; }

/* المؤقت */
.vita-timer { position: relative; width: 240px; height: 240px; margin: .4rem auto 1rem; }
.vita-timer svg { width: 100%; height: 100%; }
.vita-timer-center { position: absolute; inset: 0; display: flex; flex-direction: column; align-items: center; justify-content: center; }
.vita-timer-time { direction: ltr; font-size: 3.1rem; font-weight: 800; color: #f8fafc; font-variant-numeric: tabular-nums; line-height: 1.1; }
.vita-timer-mode { color: var(--muted); font-size: .95rem; margin-top: .25rem; }

/* المستندات */
.vita-doc { display: flex; gap: 1rem; align-items: center; flex-wrap: wrap; }
.vita-doc-icon {
  width: 54px; height: 54px; border-radius: 16px; display: grid; place-items: center; font-size: 1.7rem; flex-shrink: 0;
  background: linear-gradient(135deg, rgba(139, 92, 246, .3), rgba(6, 182, 212, .2));
}
.vita-doc-name { font-weight: 800; color: #f8fafc; font-size: 1.05rem; word-break: break-all; }
.vita-preview {
  max-height: 260px; overflow-y: auto; white-space: pre-wrap; color: #cbd5e1; font-size: .9rem;
  line-height: 1.8; background: var(--card-soft); border-radius: 12px; padding: .9rem 1rem;
}
.vita-empty { text-align: center; padding: 1.8rem 1rem; }
.vita-empty-icon { font-size: 2.6rem; }
.vita-feature-row { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: .8rem; margin-top: 1rem; }
.vita-feature-row .vita-card { margin-bottom: 0; }
.vita-feature-row b { color: #f1f5f9; }

/* الاختبار التفاعلي */
.vita-q-title { font-weight: 700; color: #f1f5f9; line-height: 1.9; font-size: 1.02rem; margin: .2rem 0 .3rem; }
.vita-score {
  display: flex; align-items: center; gap: 1.3rem; padding: 1.1rem 1.3rem; margin-bottom: 1rem; border-radius: 18px;
  background: linear-gradient(135deg, rgba(139, 92, 246, .22), rgba(6, 182, 212, .10)), var(--card);
  border: 1px solid var(--border-soft);
}
.vita-score-num { font-size: 2.4rem; font-weight: 800; color: #f8fafc; white-space: nowrap; }
.vita-score-verdict { font-size: 1.1rem; font-weight: 800; color: #f1f5f9; }
.vita-q { background: var(--card-soft); border: 1px solid var(--border-soft); border-radius: 16px; padding: .9rem 1.1rem; margin-bottom: .8rem; }
.vita-q.ok { border-color: rgba(34, 197, 94, .55); }
.vita-q.bad { border-color: rgba(239, 68, 68, .55); }
.vita-q.skip { border-color: rgba(245, 158, 11, .5); }
.vita-q-head { display: flex; justify-content: space-between; align-items: flex-start; gap: .8rem; margin-bottom: .4rem; }
.vita-q-badge { font-size: .82rem; font-weight: 700; white-space: nowrap; color: #e2e8f0; }
.vita-opt {
  display: flex; justify-content: space-between; gap: .6rem; padding: .45rem .8rem; margin: .3rem 0;
  border-radius: 10px; border: 1px solid rgba(148, 163, 184, .14); color: #cbd5e1;
}
.vita-opt.correct { background: rgba(34, 197, 94, .14); border-color: rgba(34, 197, 94, .6); color: #dcfce7; }
.vita-opt.wrong { background: rgba(239, 68, 68, .14); border-color: rgba(239, 68, 68, .6); color: #fee2e2; }
.vita-opt small { font-weight: 700; opacity: .9; white-space: nowrap; }
.vita-explain { margin-top: .55rem; color: var(--muted); font-size: .9rem; line-height: 1.8; }

/* اسأل ملفك + استمع للملخص */
.vita-sources { margin-top: .7rem; font-size: .85rem; }
.vita-sources .vita-chip { background: rgba(23, 103, 218, .18); border-color: rgba(96, 165, 250, .35); color: #dbeafe; }
.vita-listen {
  display: flex; flex-wrap: wrap; gap: .2rem .7rem; align-items: baseline;
  margin: 1.1rem 0 .6rem; padding-top: 1rem; border-top: 1px dashed rgba(148, 163, 184, .28);
}
.vita-listen b { color: #f1f5f9; font-size: 1.05rem; }

/* العرض التقديمي */
.vs-deck { display: grid; grid-template-columns: repeat(auto-fill, minmax(300px, 1fr)); gap: .9rem; margin: .2rem 0 1rem; }
.vs-card {
  aspect-ratio: 16 / 9; background: #fff; color: #1f2740; border-radius: 14px; overflow: hidden;
  display: flex; flex-direction: column; box-shadow: 0 12px 26px rgba(0, 0, 0, .35);
}
.vs-head {
  display: flex; justify-content: space-between; align-items: center; gap: .6rem; padding: .55rem .9rem;
  background: linear-gradient(135deg, #0b4dbb, #1767da); color: #fff; font-weight: 800; font-size: .95rem;
  border-bottom: 3px solid #fb9203; line-height: 1.5;
}
.vs-head b { font-size: .72rem; background: rgba(255, 255, 255, .2); border-radius: 999px; padding: .05rem .55rem; }
[data-testid="stMarkdownContainer"] .vs-card ul { margin: .6rem 0 0; padding: 0 1.7rem 0 .9rem; overflow: hidden; }
.vs-deck[dir="ltr"] .vs-card ul { padding: 0 .9rem 0 1.7rem !important; }
.vs-card li { font-size: .8rem; line-height: 1.6; color: #334155; margin-bottom: .2rem; }
.vs-cover {
  align-items: center; justify-content: center; text-align: center; padding: 1rem;
  background: linear-gradient(135deg, #0a2a66, #0b4dbb 60%, #1767da); color: #fff;
}
.vs-cover img { width: 48px; height: 48px; border-radius: 12px; margin-bottom: .55rem; }
.vs-cover-title { font-weight: 800; font-size: 1.15rem; line-height: 1.4; }
.vs-cover-sub { font-size: .8rem; opacity: .85; margin-top: .35rem; }

/* محضر الاجتماع */
.vita-minutes-title { font-size: 1.4rem; font-weight: 800; color: #f8fafc; margin-bottom: .7rem; line-height: 1.4; }
[data-testid="stMarkdownContainer"] .vita-list-card ul { margin: 0; padding-right: 1.25rem; }
.vita-list-card li { margin-bottom: .45rem; line-height: 1.8; color: #e2e8f0; }

@media (max-width: 760px) {
  .vita-hero { padding: 1rem; }
  .vita-hero-title { font-size: 1.35rem; }
}
</style>
"""


# ==================================================================
# أدوات مساعدة عامة
# ==================================================================
def esc(value):
    return html.escape("" if value is None else str(value))


def stretch_kwargs(func):
    """يعيد وسيط ملء العرض المناسب لإصدار Streamlit المثبّت."""
    try:
        params = inspect.signature(func).parameters
    except (TypeError, ValueError):
        return {}
    width = params.get("width")
    if width is not None and isinstance(width.default, str):
        return {"width": "stretch"}
    if "use_container_width" in params:
        return {"use_container_width": True}
    return {}


def html_block(markup):
    st.markdown(markup, unsafe_allow_html=True)


ASSETS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")


@st.cache_data(show_spinner=False)
def asset_data_uri(name):
    """ملف من مجلد assets كرابط data: (أو نص فارغ إذا الملف غير موجود)."""
    mime = "image/svg+xml" if name.endswith(".svg") else "image/png"
    try:
        with open(os.path.join(ASSETS_DIR, name), "rb") as f:
            return f"data:{mime};base64," + base64.b64encode(f.read()).decode("ascii")
    except OSError:
        return ""


def logo_tile(css_class):
    """أيقونة فَطِن (مصباح الفكرة)، وحرف «ف» كاحتياط إذا الصورة غير موجودة."""
    uri = asset_data_uri("fatin_icon.png")
    if not uri:
        return f'<div class="{css_class}">ف</div>'
    return f'<div class="{css_class} has-img"><img src="{uri}" alt="شعار فَطِن"></div>'


def page_icon():
    """أيقونة تبويب المتصفح؛ ترجع للإيموجي إذا الصورة غير موجودة."""
    try:
        return Image.open(os.path.join(ASSETS_DIR, "fatin_icon.png"))
    except OSError:
        return "🧠"


def login_logo():
    uri = asset_data_uri("fatin_logo.png")
    if not uri:
        return logo_tile("vita-login-logo")
    return f'<img class="vita-login-art" src="{uri}" alt="شعار فَطِن">'


def hash_password(username, password):
    return hashlib.sha256(f"vita::{username}::{password}".encode("utf-8")).hexdigest()


def time_ago(moment):
    seconds = int((datetime.now() - moment).total_seconds())
    if seconds < 60:
        return "الآن"
    if seconds < 3600:
        return f"منذ {seconds // 60} دقيقة"
    if seconds < 86400:
        return f"منذ {seconds // 3600} ساعة"
    return moment.strftime("%Y/%m/%d")


def format_duration(seconds):
    minutes = int(seconds) // 60
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}س {minutes}د"
    return f"{minutes}د"


def avatar_html(profile, size=48):
    if profile.get("avatar_img"):
        return (
            f'<img class="vita-avatar" src="{profile["avatar_img"]}" '
            f'style="width:{size}px;height:{size}px" alt="avatar"/>'
        )
    return (
        f'<div class="vita-avatar" style="width:{size}px;height:{size}px;'
        f'font-size:{int(size * 0.52)}px">{esc(profile.get("avatar", "🎓"))}</div>'
    )


def page_header(icon, title, tag, subtitle):
    html_block(
        f'<div class="vita-hero"><div class="vita-hero-icon">{icon}</div><div>'
        f'<div class="vita-hero-tag">{esc(tag)}</div>'
        f'<div class="vita-hero-title">{esc(title)}</div>'
        f'<div class="vita-hero-sub">{esc(subtitle)}</div></div></div>'
    )


def section_title(text):
    html_block(f'<div class="vita-section">{esc(text)}</div>')


def stat_tiles(items):
    """items: [(icon, value, label, tint)]"""
    tiles = "".join(
        f'<div class="vita-stat"><div class="vita-stat-icon" style="background:{tint}">{icon}</div>'
        f'<div class="vita-stat-value">{esc(value)}</div><div class="vita-stat-label">{esc(label)}</div></div>'
        for icon, value, label, tint in items
    )
    html_block(f'<div class="vita-stats">{tiles}</div>')


# ==================================================================
# الحالة والجلسة (Session State) + نظام الدخول التجريبي
# ==================================================================
def day_name(d):
    return WEEKDAY_AR[d.weekday()]


def to_iso_date(value):
    """يحوّل أي قيمة تاريخ (date/Timestamp/نص) إلى نص YYYY-MM-DD، أو None إن كانت فارغة."""
    if value is None or (isinstance(value, float) and math.isnan(value)) or value is pd.NaT:
        return None
    if isinstance(value, (datetime, pd.Timestamp)):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    try:
        return date.fromisoformat(str(value).strip()[:10]).isoformat()
    except ValueError:
        return None


def date_label(iso):
    """طريقة عرض التاريخ في قائمة الاختيار: «الأربعاء 21/10/2026»."""
    d = date.fromisoformat(iso)
    return f"{day_name(d)} {d:%d/%m/%Y}"


def tidy_sheet(df):
    """يوحّد أنواع أعمدة الجدول، ويملأ اليوم تلقائياً من التاريخ."""
    df = df.reindex(columns=SHEET_COLUMNS).reset_index(drop=True)

    def blank(value):
        return value is None or (isinstance(value, float) and math.isnan(value))

    df[COL_DATE] = df[COL_DATE].map(to_iso_date).astype(object)
    df[COL_DAY] = df[COL_DATE].map(lambda iso: day_name(date.fromisoformat(iso)) if iso else None).astype(object)
    df[COL_HOURS] = pd.to_numeric(df[COL_HOURS], errors="coerce")
    df[COL_DONE] = df[COL_DONE].map(lambda v: False if blank(v) else bool(v)).astype(bool)
    for col in (COL_SUBJECT, COL_TASK):  # خلايا فارغة بدلاً من كلمة None
        df[col] = df[col].map(lambda v: "" if blank(v) else str(v)).astype(object)
    df[COL_PRIORITY] = df[COL_PRIORITY].map(lambda v: PRIORITIES[1] if blank(v) else str(v)).astype(object)
    return df


def sample_sheet():
    today = date.today()
    rows = [
        ("الرياضيات", "مراجعة التفاضل والتكامل", 0, 2.0, PRIORITIES[0], True),
        ("الفيزياء", "حل مسائل قوانين نيوتن", 1, 1.5, PRIORITIES[0], False),
        ("الكيمياء", "تلخيص الجدول الدوري", 2, 1.0, PRIORITIES[1], False),
        ("اللغة الإنجليزية", "قراءة نص وحفظ مفردات جديدة", 3, 1.0, PRIORITIES[2], False),
        ("الأحياء", "خريطة ذهنية لانقسام الخلية", 4, 1.5, PRIORITIES[1], False),
    ]
    data = [
        {
            COL_SUBJECT: subject,
            COL_TASK: task,
            COL_DATE: (today + timedelta(days=offset)).isoformat(),
            COL_HOURS: hours,
            COL_PRIORITY: priority,
            COL_DONE: done,
        }
        for subject, task, offset, hours, priority, done in rows
    ]
    return tidy_sheet(pd.DataFrame(data))


def empty_sheet():
    return tidy_sheet(pd.DataFrame(columns=SHEET_COLUMNS))


def new_user_data(username, password, display_name=None):
    return {
        "username": username,
        "password": hash_password(username.lower(), password),
        "profile": {
            "name": display_name or username,
            "bio": "طالب طموح يستخدم فَطِن لتنظيم مذاكرته وتحقيق أهدافه الدراسية 🚀",
            "major": "",
            "avatar": "🎓",
            "avatar_img": None,
            "avatar_bytes": None,
            "joined": datetime.now(),
        },
        "stats": {
            "chats": 0,
            "messages": 0,
            "files": 0,
            "pomodoros": 0,
            "focus_seconds": 0,
            "boards": 0,
            "sheets": 0,
            "logins": 0,
        },
        "activity": [],
        "messages": [],
        "sheet": sample_sheet(),
        "sheet_v": 0,
        "notebook": {},
        "processed_files": [],
        "meetings": [],
        "pomo": {
            "mode": "focus",
            "minutes": {k: v["minutes"] for k, v in POMO_MODES.items()},
            "duration": POMO_MODES["focus"]["minutes"] * 60,
            "remaining": POMO_MODES["focus"]["minutes"] * 60,
            "running": False,
            "end_time": None,
            "history": [],
        },
    }


def init_state():
    ss = st.session_state
    ss.setdefault("users", {})
    ss.setdefault("current_user", None)
    ss.setdefault("page", "chat")
    ss.setdefault("flash", [])


def U():
    return st.session_state.users[st.session_state.current_user]


def flash(message, icon="✅", balloons=False):
    st.session_state.flash.append((message, icon, balloons))


def show_flash():
    pending = st.session_state.get("flash", [])
    st.session_state.flash = []
    for message, icon, balloons in pending:
        st.toast(message, icon=icon)
        if balloons:
            st.balloons()


def log_activity(icon, text):
    activity = U()["activity"]
    activity.insert(0, {"icon": icon, "text": text, "time": datetime.now()})
    del activity[60:]


def start_session(key, message):
    st.session_state.current_user = key
    st.session_state.page = "chat"
    U()["stats"]["logins"] += 1
    log_activity("🔐", "تسجيل الدخول إلى فَطِن")
    flash(message, icon="👋")
    st.rerun()


def do_login(username, password):
    username = (username or "").strip()
    if not username or not password:
        st.error("الرجاء إدخال اسم المستخدم وكلمة المرور.", icon="⚠️")
        return
    if len(username) < 3:
        st.error("اسم المستخدم يجب أن يتكوّن من 3 أحرف على الأقل.", icon="⚠️")
        return
    key = username.lower()
    users = st.session_state.users
    if key in users:
        if users[key]["password"] != hash_password(key, password):
            st.error("كلمة المرور غير صحيحة لهذا الحساب.", icon="🔒")
            return
        start_session(key, f"أهلاً بعودتك يا {users[key]['profile']['name']}!")
    else:
        users[key] = new_user_data(username, password)
        start_session(key, f"تم إنشاء حسابك بنجاح، مرحباً بك يا {username}!")


def demo_login():
    key = "demo"
    users = st.session_state.users
    if key not in users:
        data = new_user_data("demo", "demo", display_name="طالب فَطِن التجريبي")
        data["profile"].update(
            {
                "avatar": "🦉",
                "major": "طالب ثانوي – المسار العلمي",
                "bio": "أحب الفيزياء والبرمجة 💡 أستخدم فَطِن لتلخيص دروسي وتنظيم جدول مذاكرتي والتركيز بتقنية بومودورو.",
            }
        )
        users[key] = data
    start_session(key, "مرحباً بك في الحساب التجريبي لفَطِن ✨")


def logout():
    log_activity("🚪", "تسجيل الخروج")
    st.session_state.current_user = None
    st.session_state.pop("pending_prompt", None)
    flash("تم تسجيل الخروج بنجاح. نراك قريباً!", icon="👋")


# ==================================================================
# Gemini REST API مع البث المباشر (Streaming)
# ==================================================================
class VitaError(Exception):
    pass


def read_secret(name, default=""):
    try:
        value = st.secrets[name]
    except Exception:
        value = os.environ.get(name, default)
    return str(value or "").strip()


def get_api_key():
    return read_secret("GEMINI_API_KEY")


def configured_model():
    return read_secret("GEMINI_MODEL") or DEFAULT_MODEL


def model_candidates():
    ordered = [st.session_state.get("active_model"), configured_model()] + FALLBACK_MODELS
    seen, result = set(), []
    for model in ordered:
        if model and model not in seen:
            seen.add(model)
            result.append(model)
    return result


def api_error_message(resp):
    message = ""
    try:
        message = resp.json().get("error", {}).get("message", "")
    except ValueError:
        message = resp.text[:300]
    if resp.status_code in (401, 403) or "API key" in message:
        return "مفتاح Gemini API غير صالح أو لا يملك الصلاحية. تحقق من قيمة GEMINI_API_KEY في إعدادات الخادم."
    if resp.status_code == 429:
        return "تم تجاوز حد الاستخدام المسموح لمفتاح الـ API مؤقتاً. انتظر قليلاً ثم أعد المحاولة."
    if resp.status_code >= 500:
        return "خادم Gemini مشغول حالياً، حاول مرة أخرى بعد لحظات."
    return f"خطأ من Gemini ({resp.status_code}): {message}"


def iter_sse_text(lines):
    """يحلل أسطر Server-Sent Events القادمة من Gemini ويعيد النصوص فقط."""
    for raw in lines:
        if not raw:
            continue
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8", errors="replace")
        line = raw.strip()
        if not line.startswith("data:"):
            continue
        payload = line[5:].strip()
        if not payload or payload == "[DONE]":
            continue
        try:
            data = json.loads(payload)
        except json.JSONDecodeError:
            continue
        if "error" in data:
            raise VitaError(data["error"].get("message", "حدث خطأ غير معروف من Gemini."))
        if (data.get("promptFeedback") or {}).get("blockReason"):
            raise VitaError("تم حجب الطلب بواسطة فلاتر الأمان. حاول إعادة صياغة سؤالك.")
        for candidate in data.get("candidates") or []:
            for part in (candidate.get("content") or {}).get("parts") or []:
                if part.get("thought"):
                    continue
                text = part.get("text")
                if text:
                    yield text


def gemini_stream(contents, system_instruction=SYSTEM_INSTRUCTION, temperature=0.7):
    api_key = get_api_key()
    if not api_key:
        raise VitaError(NO_KEY_MSG)

    payload = {
        "contents": contents,
        "systemInstruction": {"parts": [{"text": system_instruction}]},
        "generationConfig": {"temperature": temperature},
    }
    headers = {"x-goog-api-key": api_key, "Content-Type": "application/json"}
    missing = []
    for model in model_candidates():
        try:
            resp = requests.post(
                f"{API_BASE}/{model}:streamGenerateContent",
                params={"alt": "sse"},
                headers=headers,
                json=payload,
                stream=True,
                timeout=(10, 180),
            )
        except requests.exceptions.RequestException:
            raise VitaError("تعذّر الاتصال بخادم Gemini. تحقق من اتصال الإنترنت ثم أعد المحاولة.")

        if resp.status_code == 404:
            missing.append(model)
            resp.close()
            continue
        if resp.status_code != 200:
            message = api_error_message(resp)
            resp.close()
            raise VitaError(message)

        st.session_state.active_model = model
        try:
            yield from iter_sse_text(resp.iter_lines())
        except requests.exceptions.RequestException:
            raise VitaError("انقطع الاتصال أثناء استقبال الإجابة. حاول مرة أخرى.")
        finally:
            resp.close()
        return

    raise VitaError("لم يتم العثور على نموذج متاح من Gemini. النماذج التي جُرّبت: " + "، ".join(missing))


# ---------------- خدمة مجانية بدون مفتاح (Pollinations) ----------------
def to_openai_messages(contents, system_instruction):
    messages = [{"role": "system", "content": system_instruction}]
    for item in contents:
        text = "".join(part.get("text", "") for part in item["parts"])
        messages.append({"role": "assistant" if item["role"] == "model" else "user", "content": text})
    return messages


def iter_openai_sse(lines):
    """يحلل بث الخدمة المجانية (صيغة OpenAI) ويعيد نص الإجابة فقط دون خطوات التفكير."""
    for raw in lines:
        if not raw:
            continue
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8", errors="replace")
        line = raw.strip()
        if not line.startswith("data:"):
            continue
        payload = line[5:].strip()
        if payload == "[DONE]":
            return
        try:
            data = json.loads(payload)
        except json.JSONDecodeError:
            continue
        if data.get("error"):
            err = data["error"]
            raise VitaError(err.get("message", "حدث خطأ أثناء تجهيز الإجابة.") if isinstance(err, dict) else str(err))
        for choice in data.get("choices") or []:
            text = (choice.get("delta") or {}).get("content")
            if text:
                yield text


def retry_after_seconds(resp):
    match = re.search(r"(?:after|wait)\s+(\d+)", resp.text or "", re.IGNORECASE)
    return int(match.group(1)) + 1 if match else 31


def free_stream(contents, system_instruction, status):
    payload = {
        "model": FREE_MODEL,
        "messages": to_openai_messages(contents, system_instruction),
        "stream": True,
        # النموذج المجاني «يفكّر» طويلاً قبل الإجابة وقد يُقطع رده؛ تفكير أقل وحدّ أعلى للإجابة = رد أسرع وكامل
        "reasoning_effort": "low",
        "max_tokens": 4000,
    }
    for attempt in range(2):
        try:
            resp = requests.post(FREE_API_URL, json=payload, stream=True, timeout=(10, 60))
        except requests.exceptions.RequestException:
            raise VitaError("تعذّر الاتصال، تحقق من الإنترنت ثم أعد المحاولة.")

        # الحد المجاني: رد واحد كل 30 ثانية تقريباً → ننتظر مرة واحدة ثم نعيد المحاولة
        if resp.status_code in (402, 429) and attempt == 0:
            wait = retry_after_seconds(resp)
            resp.close()
            if wait > FREE_MAX_WAIT:
                raise VitaError("فَطِن مشغول حالياً، أعد المحاولة بعد قليل.")
            for left in range(wait, 0, -1):
                status.info(f"فَطِن مشغول قليلاً — سيُرسل سؤالك خلال {left} ثانية...", icon="⏳")
                time.sleep(1)
            status.markdown("💭 *فَطِن يفكر...*")
            continue
        if resp.status_code != 200:
            resp.close()
            raise VitaError("فَطِن غير متاح الآن، أعد المحاولة بعد قليل.")

        try:
            yield from iter_openai_sse(resp.iter_lines())
        except requests.exceptions.RequestException:
            raise VitaError("انقطع الاتصال أثناء الإجابة، أعد المحاولة.")
        finally:
            resp.close()
        return
    raise VitaError("فَطِن مشغول حالياً، أعد المحاولة بعد قليل.")


def ai_stream(contents, system_instruction, temperature, status, fallback=None):
    """Gemini (إن وُجد مفتاح) ← الخدمة المجانية ← الرد المحلي، حتى لا يتوقف العرض أبداً."""
    providers = []
    if get_api_key():
        providers.append(("gemini", lambda: gemini_stream(contents, system_instruction, temperature)))
    providers.append(("free", lambda: free_stream(contents, system_instruction, status)))

    last_error = None
    for name, start in providers:
        produced = False
        try:
            for chunk in start():
                if not produced:
                    produced = True
                    status.empty()
                    st.session_state.active_provider = name
                yield chunk
        except VitaError as err:
            if produced:
                raise
            last_error = str(err)
            continue
        if produced:
            return

    status.empty()
    if fallback is None:
        raise VitaError(last_error or "خدمة الذكاء الاصطناعي غير متاحة حالياً.")
    st.session_state.active_provider = "local"
    text = fallback()
    for i in range(0, len(text), 12):
        yield text[i : i + 12]


def typewriter(chunks, state):
    """يحوّل أجزاء البث إلى تدفق حرفاً بحرف مع التقاط الأخطاء."""
    try:
        for chunk in chunks:
            state["text"] += chunk
            if len(chunk) <= 6:  # أجزاء البث الصغيرة تظهر حرفاً بحرف أصلاً
                yield chunk
                continue
            step = math.ceil(len(chunk) / min(30, len(chunk) // 4))
            for i in range(0, len(chunk), step):
                yield chunk[i : i + step]
                time.sleep(0.01)
    except VitaError as err:
        state["error"] = str(err)


def stream_answer(contents, system_instruction=SYSTEM_INSTRUCTION, temperature=0.7, fallback=None):
    state = {"text": "", "error": None}
    status = st.empty()
    status.markdown("💭 *فَطِن يفكر...*")
    st.write_stream(
        typewriter(ai_stream(contents, system_instruction, temperature, status, fallback), state)
    )
    status.empty()
    if state["error"]:
        st.error(state["error"], icon="⚠️")
    return state["text"], state["error"]


def tidy_math(text):
    r"""يحوّل صيغ LaTeX من نوع \[ \] و \( \) إلى $$ $$ و $ $ التي يعرضها Streamlit."""
    text = re.sub(r"\\\[(.+?)\\\]", lambda m: "$$" + m.group(1).strip() + "$$", text, flags=re.S)
    return re.sub(r"\\\((.+?)\\\)", lambda m: "$" + m.group(1).strip() + "$", text, flags=re.S)


def build_contents(messages):
    contents = []
    for msg in messages:
        if msg.get("error"):
            continue
        role = "model" if msg["role"] == "assistant" else "user"
        if contents and contents[-1]["role"] == role:
            contents[-1]["parts"][0]["text"] += "\n\n" + msg["content"]
        else:
            contents.append({"role": role, "parts": [{"text": msg["content"]}]})
    contents = contents[-MAX_HISTORY_TURNS:]
    while contents and contents[0]["role"] != "user":
        contents.pop(0)
    return contents


# ==================================================================
# الوضع المحلي الاحتياطي (يعمل بدون إنترنت ولا مفتاح)
# ==================================================================
LOCAL_NOTE = (
    "\n\n---\n*⚡ رد من وضع العرض المحلي لأن خدمة الذكاء الاصطناعي غير متاحة الآن — "
    "أعد المحاولة بعد قليل للحصول على إجابة ذكية.*"
)
DOC_LOCAL_NOTE = (
    "> ⚡ أُنشئ هذا المحتوى محلياً (بدون ذكاء اصطناعي) لأن الخدمة الذكية غير متاحة الآن — "
    "أعد المحاولة بعد قليل للحصول على نتيجة أدق.\n\n"
)

NEWTON_ANSWER = """### ⚖️ قانون نيوتن الثاني
**الفكرة:** تسارع الجسم يتناسب طردياً مع القوة المؤثرة عليه، وعكسياً مع كتلته.

**الصيغة:** `F = m × a`
- **F** القوة (نيوتن)
- **m** الكتلة (كجم)
- **a** التسارع (م/ث²)

**🛒 مثال من الحياة اليومية:**
عندما تدفع عربة تسوّق فارغة تتحرك بسهولة وبسرعة، لكن إذا امتلأت بالأغراض تحتاج إلى قوة أكبر لتحصل على نفس التسارع، لأن الكتلة زادت.

**🧮 مثال حسابي:** دفعت صندوقاً كتلته 10 كجم بقوة 20 نيوتن، إذن التسارع = 20 ÷ 10 = **2 م/ث²**.

💡 **للمذاكرة:** احفظ العلاقة على شكل مثلث (F في الأعلى، و m و a في الأسفل) لتستخرج أي متغير بسهولة."""

PLAN_ANSWER = """### 📅 خطة مذاكرة لأسبوع الاختبارات

| اليوم | الصباح (ساعتان) | المساء (ساعة ونصف) |
|---|---|---|
| السبت | المادة الأصعب: قراءة وتلخيص | حل أسئلة سابقة |
| الأحد | المادة الثانية: فهم المفاهيم | مراجعة ملخص السبت |
| الاثنين | المادة الثالثة | اختبار ذاتي سريع |
| الثلاثاء | تمارين وحل مسائل | مراجعة الأخطاء |
| الأربعاء | مراجعة شاملة للمادة الأصعب | خرائط ذهنية |
| الخميس | اختبار تجريبي كامل | راحة خفيفة |
| الجمعة | مراجعة سريعة للملخصات | نوم مبكر 😴 |

**✅ قواعد ذهبية:**
1. ذاكر بنظام **بومودورو**: 25 دقيقة تركيز ثم 5 دقائق راحة.
2. ابدأ بالمادة **الأصعب** عندما يكون ذهنك صافياً.
3. حوّل كل درس إلى **أسئلة** واختبر نفسك بدلاً من إعادة القراءة.
4. نَم **7–8 ساعات**، فالنوم يثبّت المعلومات في الذاكرة.

💡 يمكنك نقل هذه الخطة إلى صفحة **📊 منشئ الجداول** وتعديلها حسب موادك."""

ESSAY_ANSWER = """### ✍️ كيف تكتب مقالاً علمياً قوياً؟

**1. المقدمة (10%)**
- ابدأ بجملة جاذبة أو حقيقة مدهشة.
- عرّف بالموضوع واذكر **الفكرة الرئيسية** بوضوح.

**2. العرض (80%)**
- خصّص **فقرة لكل فكرة**، وابدأها بجملة مفتاحية.
- ادعم كل فكرة **بدليل**: إحصائية أو تجربة أو مرجع موثوق.
- استخدم أدوات الربط: *علاوة على ذلك، في المقابل، نتيجة لذلك*.

**3. الخاتمة (10%)**
- لخّص الأفكار الرئيسية دون تكرار حرفي.
- اختم بتوصية أو سؤال يفتح آفاقاً جديدة.

**🔍 قبل التسليم:**
- راجع الإملاء وعلامات الترقيم.
- تأكد من توثيق المراجع.
- اقرأ المقال بصوت عالٍ لتكتشف الجمل الطويلة أو الغامضة."""

QUADRATIC_ANSWER = """### 🔢 حل معادلة تربيعية خطوة بخطوة

**المثال:** `x² − 5x + 6 = 0`

**الخطوة 1: حدّد المعاملات:** `a = 1` ، `b = −5` ، `c = 6`

**الخطوة 2: احسب المميز:** `Δ = b² − 4ac = 25 − 24 = 1`

بما أن **Δ أكبر من صفر**، فللمعادلة حلّان حقيقيان مختلفان.

**الخطوة 3: طبّق القانون العام:** `x = (−b ± √Δ) / 2a = (5 ± 1) / 2`

**الخطوة 4: استخرج الحلّين:**
- `x₁ = (5 + 1) / 2 = 3`
- `x₂ = (5 − 1) / 2 = 2`

**✅ التحقق:** عند التعويض بـ `x = 3` نحصل على `9 − 15 + 6 = 0` ✓

💡 **طريقة أسرع (التحليل):** ابحث عن عددين حاصل ضربهما 6 ومجموعهما −5، وهما −2 و −3، إذن `(x − 2)(x − 3) = 0`."""

POMODORO_ANSWER = """### 🍅 تقنية بومودورو للتركيز
1. اختر مهمة واحدة فقط.
2. اضبط المؤقت على **25 دقيقة** وركّز دون مقاطعة.
3. خذ استراحة قصيرة مدتها **5 دقائق**.
4. بعد 4 جلسات خذ استراحة طويلة **15–30 دقيقة**.

💡 جرّبها الآن من صفحة **👤 الملف الشخصي والإنتاجية**، فالمؤقت جاهز ويحسب جلساتك تلقائياً!"""

IDENTITY_ANSWER = """أنا **فَطِن** 👋، مساعدك الدراسي الذكي!

أستطيع مساعدتك في:
- 💬 شرح الدروس والإجابة عن أسئلتك.
- 📚 تلخيص ملفاتك وتحويلها إلى اختبارات وخرائط مفاهيم.
- 📊 تنظيم جدول مذاكرتك.
- ⏱️ التركيز بتقنية بومودورو."""

GREETING_ANSWER = (
    "أهلاً وسهلاً بك! 😊 أنا **فَطِن**، مساعدك الدراسي. اسألني عن أي درس، أو جرّب أحد الاقتراحات: "
    "قانون نيوتن، خطة مذاكرة، كتابة مقال، أو حل معادلة تربيعية."
)
THANKS_ANSWER = "العفو! 🌟 سعيد بمساعدتك. بالتوفيق في مذاكرتك، وأنا هنا متى احتجت أي شيء."

DEFAULT_ANSWER = """سؤال جميل! 🤔 لا أستطيع الإجابة بدقة عن «{q}» في هذه اللحظة لأن خدمة الذكاء الاصطناعي مشغولة، فأعد إرسال سؤالك بعد نصف دقيقة.

وفي هذه الأثناء، إليك طريقة فعّالة لمذاكرة أي موضوع:
1. **اقرأ الفكرة العامة** أولاً قبل التفاصيل.
2. **لخّص بكلماتك** في 3–5 نقاط.
3. **اختبر نفسك** بأسئلة قصيرة (جرّب صفحة 📚 مساعد المستندات).
4. **راجع بعد يوم ثم بعد أسبوع** (التكرار المتباعد).
5. **ركّز 25 دقيقة** باستخدام مؤقت بومودورو في صفحة 👤 الملف الشخصي."""

# (الكلمات المفتاحية، الرد، مطابقة الكلمة كاملة؟)
LOCAL_CHAT_RULES = [
    (("نيوتن", "newton"), NEWTON_ANSWER, False),
    (("خطة مذاكرة", "خطة للمذاكرة", "جدول مذاكرة", "أسبوع الاختبارات", "خطة دراسية"), PLAN_ANSWER, False),
    (("مقال",), ESSAY_ANSWER, False),
    (("تربيعية", "معادلة"), QUADRATIC_ANSWER, False),
    (("بومودورو", "pomodoro", "التركيز", "أركز"), POMODORO_ANSWER, False),
    (
        ("من أنت", "ما اسمك", "عرف بنفسك", "عرفني بنفسك", "مين انت", "وش اسمك", "ايش اسمك", "who are you", "your name"),
        IDENTITY_ANSWER,
        True,
    ),
    (("شكرا", "مشكور", "يعطيك العافية", "thanks", "thank you"), THANKS_ANSWER, True),
]
GREETING_WORDS = ("مرحبا", "السلام عليكم", "أهلا", "هلا", "hello", "hi", "صباح الخير", "مساء الخير")

AR_DIACRITICS = re.compile(r"[ً-ْٰـ]")
WORD_RE = re.compile(r"[A-Za-zء-يً-ْ]{3,}")
AR_STOPWORDS = """
من في على الى إلى عن ان أن إن كان كانت يكون تكون هذا هذه ذلك تلك هؤلاء التي الذي الذين او أو ثم ما ماذا
لا لم لن قد كل بعض هو هي هم هن نحن انت أنت انا أنا مع عند بين حتى اذا إذا كما اي أي به بها له لها لهم
فيه فيها منه منها عليه عليها عنه عنها وهو وهي يتم تم اكثر أكثر ايضا أيضا غير بعد قبل حيث لكن ولكن ذات مثل
هناك هنا خلال كيف متى لماذا هل عندما بينما ضمن نحو لدى منذ سوف اما أما وقد فقد لقد كذلك بسبب جدا يمكن
عدة احد أحد دون وفي ومن وعلى والتي والذي وهذا وهذه فهو فهي ليس ليست كانوا تكون يكونون الى عليهم
جميع داخل خارج لأن لأنها لأنه أنها أنه عليهما تحتوي يحتوي تتكون يتكون تقوم يقوم تعد يعد تعتبر يعتبر
تنتج ينتج اللازمة اللازم مسؤولة مسؤول باستخدام استخدام أيضاً بشكل خاصة عام عامة كبير كبيرة
the and for are with that this from into was were have has had not but you your they their its can will
also more than which about been when what how
""".split()


def normalize_ar(text):
    text = AR_DIACRITICS.sub("", text)
    for src, dst in (("أ", "ا"), ("إ", "ا"), ("آ", "ا"), ("ة", "ه"), ("ى", "ي")):
        text = text.replace(src, dst)
    return text.lower()


def strip_prefix(word):
    """يزيل حروف العطف والجر الملتصقة: والخلية / بالخلية / للخلية ← الخلية."""
    word = AR_DIACRITICS.sub("", word)
    for prefix in ("وال", "بال", "كال", "فال"):
        if word.startswith(prefix) and len(word) > 5:
            return word[1:]
    if word.startswith("لل") and len(word) > 4:
        return "ال" + word[2:]
    return word


def word_key(word):
    key = normalize_ar(strip_prefix(word))
    if key.startswith("ال") and len(key) > 4:
        key = key[2:]
    return key


STOP_KEYS = {word_key(w) for w in AR_STOPWORDS}


def shorten(text, max_words):
    words = text.split()
    return " ".join(words[:max_words]) + ("…" if len(words) > max_words else "")


def count_ar(n, one, two, few, many):
    """صياغة العدد بالعربية: مرة واحدة / مرتين / 3 مرات / 11 مرة."""
    if n == 1:
        return one
    if n == 2:
        return two
    if 3 <= n % 100 <= 10:
        return f"{n} {few}"
    return f"{n} {many}"


def attached_prefix(token):
    """حرف الجر أو العطف الملتصق بالكلمة ليبقى قبل الفراغ في الأسئلة: بالخلية ← بـ_____"""
    if token[:3] in ("وال", "بال", "كال", "فال"):
        return token[0] + "ـ"
    if token.startswith("لل"):
        return "لـ"
    return ""


def local_chat_answer(prompt):
    question = " " + " ".join(re.sub(r"[^\w\s]", " ", normalize_ar(prompt)).split()) + " "

    def mentions(keys, whole):
        if whole:
            return any(f" {normalize_ar(k)} " in question for k in keys)
        return any(normalize_ar(k) in question for k in keys)

    for keys, answer, whole in LOCAL_CHAT_RULES:
        if mentions(keys, whole):
            return answer + LOCAL_NOTE
    if len(prompt.split()) <= 5 and mentions(GREETING_WORDS, True):
        return GREETING_ANSWER + LOCAL_NOTE
    return DEFAULT_ANSWER.format(q=shorten(prompt, 12)) + LOCAL_NOTE


def split_sentences(text):
    parts = re.split(r"(?<=[.!؟?؛])\s+|\n+", text)
    sentences = [re.sub(r"\s+", " ", p).strip(" -•*\t") for p in parts]
    sentences = [s for s in sentences if len(s.split()) >= 4]
    words = text.split()
    if len(sentences) < 3 and len(words) > 60:  # نص بلا علامات ترقيم: نقسمه إلى مقاطع
        sentences = [" ".join(words[i : i + 20]) for i in range(0, len(words), 20)]
    return sentences


def analyze_document(text):
    sentences = split_sentences(text)
    counts, forms, sent_keys = Counter(), {}, []
    for sentence in sentences:
        keys = []
        for word in WORD_RE.findall(sentence):
            key = word_key(word)
            if len(key) < 3 or key in STOP_KEYS:
                continue
            counts[key] += 1
            forms.setdefault(key, Counter())[strip_prefix(word)] += 1
            keys.append(key)
        sent_keys.append(keys)
    best_forms = {k: v.most_common(1)[0][0] for k, v in forms.items()}

    def concept_score(key):
        # الأسماء المعرّفة (الخلية، النواة) والمصطلحات اللاتينية غالباً هي المفاهيم الأهم
        form = best_forms[key]
        return counts[key] * (1.5 if form.startswith("ال") or form.isascii() else 1.0)

    return {
        "sentences": sentences,
        "sent_keys": sent_keys,
        "counts": counts,
        "forms": best_forms,
        "keywords": sorted(counts, key=concept_score, reverse=True)[:40],
    }


def top_sentences(info, n):
    scored = []
    for i, (sentence, keys) in enumerate(zip(info["sentences"], info["sent_keys"])):
        if keys:
            score = sum(info["counts"][k] for k in set(keys)) / math.sqrt(len(sentence.split()))
            scored.append((score, i))
    best = sorted(sorted(scored, reverse=True)[:n], key=lambda item: item[1])
    return [info["sentences"][i] for _, i in best]


def local_summary(info):
    sentences, forms, counts = info["sentences"], info["forms"], info["counts"]
    if not sentences or not info["keywords"]:
        return None
    keywords = info["keywords"][:8]
    words = sum(len(s.split()) for s in sentences)
    lines = [
        "### 📝 الملخص التنفيذي",
        DOC_LOCAL_NOTE,
        "**🔎 نظرة عامة**",
        " ".join(shorten(s, 40) for s in sentences[:2]),
        "",
        "**📌 أهم النقاط**",
    ]
    lines += [f"- {shorten(s, 35)}" for s in top_sentences(info, 6)]
    lines += ["", "**🔑 المفاهيم الأساسية**"]
    lines += [
        f"- **{forms[k]}**: ورد {count_ar(counts[k], 'مرة واحدة', 'مرتين', 'مرات', 'مرة')} في المستند"
        for k in keywords
    ]
    lines += [
        "",
        "**📊 عن المستند**",
        f"- عدد الجمل: {len(sentences)}",
        f"- عدد الكلمات: {words:,}",
        f"- وقت القراءة التقديري: {max(1, round(words / 200))} دقيقة",
        "",
        "**💡 نصائح للمذاكرة**",
        f"- ابدأ بالمفاهيم الأكثر تكراراً: {'، '.join(forms[k] for k in keywords[:3])}.",
        "- حوّل كل نقطة من النقاط أعلاه إلى سؤال واختبر نفسك.",
        "- استخدم زر «❓ اختبار سريع» لتوليد أسئلة تدريبية من نفس الملف.",
    ]
    return "\n".join(lines)


QUIZ_LETTERS = ["أ", "ب", "ج", "د"]


def local_quiz_data(info, n_questions, difficulty, seed):
    """اختبار محلي (بدون ذكاء اصطناعي) بنفس صيغة أسئلة الاختبار التفاعلي."""
    rng = random.Random(seed)
    forms, counts = info["forms"], info["counts"]
    pool = info["keywords"][:20]
    if len(pool) < 4:
        return None
    candidates = [
        (s, keys) for s, keys in zip(info["sentences"], info["sent_keys"]) if 5 <= len(s.split()) <= 45
    ]
    rng.shuffle(candidates)
    candidates.sort(key=lambda item: -max([counts[k] for k in item[1] if k in pool] or [0]))

    questions, used = [], set()
    for sentence, keys in candidates:
        if len(questions) >= n_questions:
            break
        targets = [k for k in keys if k in pool and k not in used]
        if not targets:
            continue
        key = max(targets, key=lambda k: counts[k])
        token = next((w for w in WORD_RE.findall(sentence) if word_key(w) == key), None)
        if not token:
            continue
        used.add(key)
        others = [k for k in pool if k != key and forms[k] != forms[key]]
        source_line = f"ورد في المستند: «{shorten(sentence, 30)}»"
        if (len(questions) + 1) % 3 == 0:
            if rng.random() < 0.5:
                statement, answer = sentence, 0
            else:
                statement, answer = sentence.replace(token, forms[rng.choice(others)], 1), 1
            questions.append(
                {"question": f"صح أم خطأ: {shorten(statement, 50)}", "options": ["صح", "خطأ"],
                 "answer": answer, "explanation": source_line}
            )
            continue
        if difficulty == "صعب":
            others = others[:6]
        elif difficulty == "سهل":
            others = others[-8:]
        options = [forms[key]] + [forms[k] for k in rng.sample(others, min(3, len(others)))]
        rng.shuffle(options)
        blank = sentence.replace(token, attached_prefix(token) + "_____", 1)
        questions.append(
            {"question": f"أكمل الفراغ: {shorten(blank, 50)}", "options": options,
             "answer": options.index(forms[key]), "explanation": source_line}
        )
    return questions or None


def quiz_markdown(questions, difficulty, local=False):
    """نسخة نصية من الاختبار مع مفتاح الإجابات (للتنزيل وسجل المستندات)."""
    lines = [f"### ❓ اختبار سريع: {len(questions)} أسئلة (مستوى {difficulty})"]
    if local:
        lines.append(DOC_LOCAL_NOTE)
    for number, q in enumerate(questions, 1):
        lines.append(f"\n**{number}. {q['question']}**")
        lines += [f"- {QUIZ_LETTERS[i]}) {opt}" for i, opt in enumerate(q["options"])]
    lines += ["", "---", "### ✅ مفتاح الإجابات"]
    for number, q in enumerate(questions, 1):
        correct = q["options"][q["answer"]]
        explanation = f" — {q['explanation']}" if q.get("explanation") else ""
        lines.append(f"{number}. **{QUIZ_LETTERS[q['answer']]}) {correct}**{explanation}")
    return "\n".join(lines)


def local_quiz(info, n_questions, difficulty, seed):
    questions = local_quiz_data(info, n_questions, difficulty, seed)
    return quiz_markdown(questions, difficulty, local=True) if questions else None


def local_mindmap(info):
    forms, keywords = info["forms"], info["keywords"]
    if len(keywords) < 2:
        return None
    root, branches = keywords[0], keywords[1:6]
    linked = Counter()
    for keys in info["sent_keys"]:
        present = sorted({k for k in keys if k in keywords[:12]})
        for a, b in combinations(present, 2):
            linked[(a, b)] += 1

    lines = [f"### 🎯 {forms[root]}", DOC_LOCAL_NOTE]
    for key in branches:
        lines.append(f"- **🔷 {forms[key]}**")
        examples = [s for s, keys in zip(info["sentences"], info["sent_keys"]) if key in keys][:2]
        lines += [f"  - 🔹 {shorten(s, 14)}" for s in examples]
        related = [b if a == key else a for (a, b), _ in linked.most_common() if key in (a, b)][:3]
        if related:
            lines.append(f"  - ▫️ يرتبط بـ: {'، '.join(forms[r] for r in related)}")
    lines += ["", "**🔗 العلاقات بين المفاهيم**"]
    pairs = linked.most_common(5)
    if pairs:
        lines += [
            f"- «{forms[a]}» و«{forms[b]}» يظهران معاً في {count_ar(n, 'جملة واحدة', 'جملتين', 'جمل', 'جملة')}"
            for (a, b), n in pairs
        ]
    else:
        lines.append(f"- جميع الفروع تتفرع من الفكرة الرئيسية «{forms[root]}».")
    return "\n".join(lines)


def local_notebook(kind, text, n_questions, difficulty):
    info = analyze_document(text)
    if kind == "summary":
        result = local_summary(info)
    elif kind == "quiz":
        result = local_quiz(info, n_questions, difficulty, hashlib.md5(text[:5000].encode("utf-8")).hexdigest())
    else:
        result = local_mindmap(info)
    return result or (DOC_LOCAL_NOTE + "المستند قصير جداً لاستخراج نتيجة مفيدة محلياً. جرّب ملفاً أطول.")


# ==================================================================
# صفحة تسجيل الدخول
# ==================================================================
def render_login():
    _, center, _ = st.columns([1, 1.6, 1])
    with center:
        html_block(
            f'<div class="vita-login-brand">{login_logo()}'
            '<div class="vita-login-title">فَطِن</div>'
            '<div class="vita-login-sub">مساعدك الدراسي الذكي — ذكاء اصطناعي، تنظيم، وتركيز في مكان واحد</div></div>'
        )
        with st.form("login_form", clear_on_submit=False):
            html_block('<div class="vita-section">🔐 تسجيل الدخول أو إنشاء حساب</div>')
            username = st.text_input("اسم المستخدم", placeholder="مثال: sara_2026", max_chars=30)
            password = st.text_input("كلمة المرور", type="password", placeholder="اختر أي كلمة مرور")
            st.caption("إذا لم يكن الحساب موجوداً سيتم إنشاؤه تلقائياً بنفس البيانات.")
            submitted = st.form_submit_button("دخول إلى فَطِن", type="primary")
        if submitted:
            do_login(username, password)

        html_block('<div class="vita-or">أو</div>')
        if st.button("⚡ تسجيل الدخول للتجربة", key="demo_login_btn"):
            demo_login()

        features = "".join(
            f"<div class='vita-feature'><div>{label.split(' ', 1)[0]}</div>{esc(label.split(' ', 1)[1])}</div>"
            for label in PAGES.values()
        )
        html_block(f'<div class="vita-features">{features}</div>')
        html_block(
            '<div class="vita-note">نسخة تجريبية للعرض: الحسابات والبيانات تُحفظ مؤقتاً في جلسة المتصفح الحالية فقط.</div>'
        )


# ==================================================================
# الشريط الجانبي
# ==================================================================
def render_sidebar():
    u = U()
    profile, stats, pomo = u["profile"], u["stats"], u["pomo"]
    with st.sidebar:
        html_block(
            f'<div class="vita-brand">{logo_tile("vita-logo")}<div>'
            '<div class="vita-brand-name">فَطِن</div>'
            '<div class="vita-brand-sub">مساعدك الدراسي الذكي</div></div></div>'
        )
        html_block(
            f'<div class="vita-user">{avatar_html(profile, 44)}<div>'
            f'<div class="vita-user-name">{esc(profile["name"])}</div>'
            f'<div class="vita-user-handle"><span class="vita-ltr">@{esc(u["username"])}</span></div></div></div>'
        )
        html_block('<div class="vita-side-label">القائمة الرئيسية</div>')
        st.radio(
            "القائمة الرئيسية",
            list(PAGES),
            format_func=PAGES.get,
            key="page",
            label_visibility="collapsed",
        )
        html_block(
            '<div class="vita-mini-stats">'
            f'<div class="vita-mini"><b>{stats["chats"]}</b><span>محادثات</span></div>'
            f'<div class="vita-mini"><b>{stats["files"]}</b><span>ملفات</span></div>'
            f'<div class="vita-mini"><b>{stats["pomodoros"]}</b><span>بومودورو</span></div>'
            "</div>"
        )
        if pomo["running"]:
            left = max(0, int(pomo["end_time"] - time.time()))
            html_block(
                f'<div class="vita-status">⏱️ {POMO_MODES[pomo["mode"]]["label"]} جارية — '
                f"متبقٍ {math.ceil(left / 60)} د</div>"
            )
        st.button("🚪 تسجيل الخروج", key="logout_btn", on_click=logout)
        html_block('<div class="vita-side-footer">فَطِن v1.0 · مشروع طلابي 🎓</div>')


# ==================================================================
# 1) الدردشة الذكية
# ==================================================================
def reset_chat():
    u = U()
    if u["messages"]:
        log_activity("🧹", "بدأت محادثة جديدة مع فَطِن")
    u["messages"] = []
    flash("تم تصفير المحادثة — ابدأ محادثة جديدة!", icon="🧹")


def queue_prompt(text):
    st.session_state.pending_prompt = text


def page_chat():
    u = U()
    page_header(
        "💬",
        "الدردشة الذكية",
        "دردشة فَطِن",
        "اسأل فَطِن أي سؤال دراسي واحصل على إجابة منظمة تُكتب أمامك مباشرة.",
    )

    info_col, btn_col = st.columns([3, 1])
    with info_col:
        html_block(
            '<div class="vita-chips">'
            f'<span class="vita-chip">💬 المحادثات: {u["stats"]["chats"]}</span>'
            f'<span class="vita-chip">✉️ الرسائل في هذه المحادثة: {len(u["messages"])}</span>'
            "</div>"
        )
    with btn_col:
        st.button("🧹 محادثة جديدة", key="reset_chat_btn", on_click=reset_chat)

    user_avatar = u["profile"].get("avatar_bytes") or u["profile"].get("avatar", "🎓")

    if not u["messages"]:
        html_block(
            f'<div class="vita-welcome">{logo_tile("vita-login-logo")}'
            f'<div class="vita-welcome-title">أهلاً {esc(u["profile"]["name"])}، أنا فَطِن 👋</div>'
            '<div class="vita-welcome-sub">مساعدك الدراسي الذكي. اختر اقتراحاً أو اكتب سؤالك بالأسفل.</div></div>'
        )
        cols = st.columns(2)
        for i, (icon, text) in enumerate(CHAT_SUGGESTIONS):
            cols[i % 2].button(
                f"{icon} {text}", key=f"suggest_{i}", on_click=queue_prompt, args=(text,)
            )

    for msg in u["messages"]:
        avatar = ASSISTANT_AVATAR if msg["role"] == "assistant" else user_avatar
        with st.chat_message(msg["role"], avatar=avatar):
            st.markdown(tidy_math(msg["content"]))

    prompt = st.chat_input("اكتب سؤالك لفَطِن هنا...")
    if not prompt:
        prompt = st.session_state.pop("pending_prompt", None)
    if not prompt:
        return

    if not u["messages"]:
        u["stats"]["chats"] += 1
        log_activity("💬", f"بدأت محادثة جديدة: «{prompt[:40]}»")
    u["messages"].append({"role": "user", "content": prompt})
    u["stats"]["messages"] += 1

    with st.chat_message("user", avatar=user_avatar):
        st.markdown(prompt)
    with st.chat_message("assistant", avatar=ASSISTANT_AVATAR):
        text, error = stream_answer(
            build_contents(u["messages"]), fallback=lambda: local_chat_answer(prompt)
        )

    if error:
        content = (text + "\n\n" if text else "") + f"⚠️ {error}"
        u["messages"].append({"role": "assistant", "content": content, "error": True})
    else:
        u["messages"].append({"role": "assistant", "content": text or "…"})
    st.rerun()


# ==================================================================
# 2) السبورة التفاعلية (دفتر ملاحظات بأوراق حقيقية)
# ==================================================================
WHITEBOARD_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "whiteboard.html")


@st.cache_data(show_spinner=False)
def whiteboard_markup(username, mtime):
    """الدفتر تطبيق مستقل (HTML/JS) يعمل داخل الصفحة؛ نمرر له اسم المستخدم ليحفظ صفحاته باسمه."""
    with open(WHITEBOARD_FILE, encoding="utf-8") as fh:
        return fh.read().replace('"__VITA_USER__"', json.dumps(username))


def page_board():
    u = U()
    page_header(
        "🎨",
        "السبورة التفاعلية",
        "دفتر فَطِن",
        "دفتر بأوراق مسطّرة ومربعات، صفحات متعددة، مسطرة ومنقلة حقيقيتان تتحركان، صور، وحفظ PDF.",
    )
    components.html(
        whiteboard_markup(u["username"], os.path.getmtime(WHITEBOARD_FILE)), height=880, scrolling=False
    )
    st.caption(
        "💡 صفحاتك تُحفظ تلقائياً في هذا المتصفح. «📏 مسطرة» و«📐 منقلة» تتحركان وتدوران فوق الورقة، "
        "و«🏞️ صورة» تضيف صورة تحرّكها وتكبّرها. «⛶ ملء الشاشة» للرسم على كامل الشاشة، "
        "و«⬇️ PDF» لحفظ كل الصفحات في ملف واحد."
    )


# ==================================================================
# 3) منشئ الجداول
# ==================================================================
def set_sheet(df, message, icon="📊"):
    u = U()
    u["sheet"] = df
    u["sheet_v"] += 1
    flash(message, icon=icon)


def apply_sheet_edits():
    """يطبّق تعديلات الجدول فور حدوثها، فيُكتب اليوم تلقائياً بعد اختيار التاريخ."""
    u = U()
    state = st.session_state.get(f"sheet_editor_{u['sheet_v']}") or {}
    df = u["sheet"].copy().reset_index(drop=True)
    for row, changes in (state.get("edited_rows") or {}).items():
        for column, value in changes.items():
            if column in df.columns:
                df.at[int(row), column] = value
    deleted = [int(i) for i in state.get("deleted_rows") or []]
    if deleted:
        df = df.drop(index=deleted)
    added = [{k: v for k, v in row.items() if k in SHEET_COLUMNS} for row in state.get("added_rows") or []]
    if added:
        df = pd.concat([df, pd.DataFrame(added)], ignore_index=True)
    u["sheet"] = tidy_sheet(df)
    u["sheet_v"] += 1


def save_sheet():
    u = U()
    u["stats"]["sheets"] += 1
    log_activity("💾", "حفظت جدول المذاكرة")
    flash("تم حفظ الجدول في جلستك", icon="💾")


def on_sheet_export():
    log_activity("⬇️", "صدّرت جدول المذاكرة بصيغة CSV")


def page_sheets():
    u = U()
    page_header(
        "📊",
        "منشئ الجداول",
        "Data Sheets",
        "أنشئ جدول مذاكرتك، عدّل الخلايا مباشرة، أضف صفوفاً أو احذفها، ثم صدّره بصيغة CSV.",
    )

    u["sheet"] = tidy_sheet(u["sheet"])  # يحوّل الجداول القديمة إلى الصيغة الجديدة للتاريخ
    # قائمة تواريخ للاختيار (أسبوعان مضيا + ستة أشهر قادمة) بدلاً من كتابة التاريخ يدوياً
    today = date.today()
    date_options = [(today + timedelta(days=offset)).isoformat() for offset in range(-14, 181)]
    date_options = sorted(set(date_options) | set(u["sheet"][COL_DATE].dropna()))

    # القيم الافتراضية للصف الجديد: تاريخ اليوم (ويُكتب اليوم تلقائياً)، ساعة واحدة، أولوية متوسطة
    column_config = {
        COL_SUBJECT: st.column_config.TextColumn(COL_SUBJECT, help="اسم المادة الدراسية", default=""),
        COL_TASK: st.column_config.TextColumn(COL_TASK, help="ما الذي ستذاكره؟", width="medium", default=""),
        COL_DATE: st.column_config.SelectboxColumn(
            COL_DATE, options=date_options, format_func=date_label, help="اختر التاريخ من القائمة",
            width="medium", default=today.isoformat(),
        ),
        COL_DAY: st.column_config.TextColumn(COL_DAY, help="يُكتب تلقائياً حسب التاريخ", disabled=True),
        COL_HOURS: st.column_config.NumberColumn(
            COL_HOURS, min_value=0.0, max_value=24.0, step=0.5, format="%.1f", default=1.0
        ),
        COL_PRIORITY: st.column_config.SelectboxColumn(COL_PRIORITY, options=PRIORITIES, default=PRIORITIES[1]),
        COL_DONE: st.column_config.CheckboxColumn(COL_DONE, default=False),
    }

    section_title("🗓️ جدول المذاكرة")
    st.caption(
        "💡 انقر على أي خلية لتعديلها، واختر التاريخ من القائمة فيُكتب اليوم تلقائياً. "
        "استخدم الصف الأخير (+) لإضافة مهمة، وحدّد صفاً ثم اضغط Delete لحذفه."
    )
    html_block('<div style="height:1.1rem"></div>')
    edited = st.data_editor(
        u["sheet"],
        key=f"sheet_editor_{u['sheet_v']}",
        num_rows="dynamic",
        hide_index=True,
        column_config=column_config,
        # الجدول يُرسم من اليسار لليمين، لذا نعكس ترتيب الأعمدة ليُقرأ من اليمين كالعربية
        column_order=list(reversed(SHEET_COLUMNS)),
        on_change=apply_sheet_edits,
        **stretch_kwargs(st.data_editor),
    )

    total = len(edited)
    if COL_HOURS in edited.columns:
        hours = float(pd.to_numeric(edited[COL_HOURS], errors="coerce").fillna(0).sum())
    else:
        hours = 0.0
    done = int(edited[COL_DONE].eq(True).sum()) if COL_DONE in edited.columns else 0
    percent = int(round(done / total * 100)) if total else 0

    stat_tiles(
        [
            ("📋", total, "إجمالي المهام", "rgba(139,92,246,.18)"),
            ("⏳", f"{hours:g}", "ساعات المذاكرة المخططة", "rgba(6,182,212,.18)"),
            ("✅", done, "مهام مُنجزة", "rgba(34,197,94,.18)"),
            ("📈", f"{percent}%", "نسبة الإنجاز", "rgba(245,158,11,.18)"),
        ]
    )
    st.progress(percent / 100)

    csv_bytes = edited.to_csv(index=False).encode("utf-8-sig")
    b1, b2, b3, b4 = st.columns(4)
    b1.button("💾 حفظ الجدول", key="sheet_save", on_click=save_sheet, type="primary")
    b2.download_button(
        "⬇️ تصدير CSV",
        data=csv_bytes,
        file_name=f"fatin_study_plan_{date.today():%Y%m%d}.csv",
        mime="text/csv",
        key="sheet_export",
        on_click=on_sheet_export,
    )
    b3.button(
        "🔄 استعادة النموذج",
        key="sheet_sample",
        on_click=set_sheet,
        args=(sample_sheet(), "تمت استعادة جدول المذاكرة النموذجي", "🔄"),
    )
    b4.button(
        "🧾 جدول فارغ",
        key="sheet_empty",
        on_click=set_sheet,
        args=(empty_sheet(), "تم إنشاء جدول فارغ جديد", "🧾"),
    )


# ==================================================================
# 4) مساعد المستندات
# ==================================================================
# ---------------- قراءة الملفات بكل أنواعها ----------------
# كل ملف يتحول إلى «مقاطع»: ("text", نص) أو ("image", صورة JPEG, وصف) تُقرأ لاحقاً بالتعرف الضوئي (OCR)
TEXT_EXTS = {
    "txt", "md", "markdown", "csv", "tsv", "log", "xml", "yaml", "yml", "ini", "cfg", "tex", "srt", "vtt",
    "py", "js", "ts", "java", "c", "cpp", "h", "cs", "go", "rb", "php", "swift", "kt", "sql", "css", "sh", "bat",
}
IMAGE_EXTS = {"png", "jpg", "jpeg", "webp", "bmp", "gif", "tif", "tiff", "jfif"}
MEDIA_EXTS = {"mp3", "wav", "m4a", "aac", "ogg", "flac", "mp4", "mov", "avi", "mkv", "webm", "wmv"}
ARCHIVE_EXTS = {"zip", "rar", "7z", "tar", "gz", "exe", "msi", "dll", "apk", "iso"}
MAX_OCR_PAGES = 40
OCR_MAX_SIDE = 1600
MIN_PAGE_TEXT = 25  # صفحة PDF بنص أقل من هذا تُعامل كصورة وتُقرأ بالـ OCR

W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
A_NS = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
ODF_TEXT_NS = "{urn:oasis:names:tc:opendocument:xmlns:text:1.0}"

FILE_KINDS = {
    "pdf": ("📕", "PDF", "صفحة"),
    "word": ("📘", "Word", "صفحة"),
    "slides": ("📙", "عرض تقديمي", "شريحة"),
    "sheet": ("📗", "جدول بيانات", "ورقة"),
    "image": ("🖼️", "صورة", "صورة"),
    "text": ("📄", "ملف نصي", "صفحة"),
}


class UnsupportedFile(Exception):
    pass


def decode_text_bytes(data):
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", errors="replace")
    for encoding in ("utf-8-sig", "cp1256"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")


def looks_binary(data):
    sample = data[:4000]
    if not sample:
        return False
    if b"\x00" in sample:
        return True
    control = sum(1 for b in sample if b < 9 or 13 < b < 32)
    return control / len(sample) > 0.05


def image_to_jpeg(image):
    """يجهّز الصورة للقراءة: تدوير صحيح، خلفية بيضاء للشفافية، وتصغير لسرعة الـ OCR."""
    image = ImageOps.exif_transpose(image)
    if image.mode in ("RGBA", "LA", "P"):
        image = image.convert("RGBA")
        background = Image.new("RGB", image.size, "white")
        background.paste(image, mask=image.split()[-1])
        image = background
    image = image.convert("RGB")
    image.thumbnail((OCR_MAX_SIDE, OCR_MAX_SIDE))
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=90)
    return buffer.getvalue()


def xml_lines(xml_bytes, para_tag, text_tag):
    root = ET.fromstring(xml_bytes)
    lines = []
    for para in root.iter(para_tag):
        line = "".join(node.text or "" for node in para.iter(text_tag)).strip()
        if line:
            lines.append(line)
    return lines


def zip_media_images(archive, prefix, limit=MAX_OCR_PAGES):
    names = sorted(
        n for n in archive.namelist()
        if n.startswith(prefix) and n.rsplit(".", 1)[-1].lower() in IMAGE_EXTS
    )
    segments = []
    for n, name in enumerate(names[:limit], 1):
        try:
            image = Image.open(io.BytesIO(archive.read(name)))
            if min(image.size) >= 200:  # نتجاهل الأيقونات الصغيرة
                segments.append(("image", image_to_jpeg(image), f"صورة {n}"))
        except Exception:
            continue
    return segments


def render_pdf_page(data, index, pdf_cache):
    """يرسم صفحة PDF كصورة (pypdfium2)، أو يأخذ أكبر صورة مضمّنة فيها كحل بديل."""
    if pdfium is not None:
        try:
            if "doc" not in pdf_cache:
                pdf_cache["doc"] = pdfium.PdfDocument(data)
            page = pdf_cache["doc"][index]
            width, height = page.get_size()
            scale = min(3.0, OCR_MAX_SIDE / max(width, height, 1))
            return image_to_jpeg(page.render(scale=scale).to_pil())
        except Exception:
            pass
    try:
        page = pdf_cache["reader"].pages[index]
        images = [img.image for img in page.images if img.image is not None]
        if images:
            return image_to_jpeg(max(images, key=lambda im: im.size[0] * im.size[1]))
    except Exception:
        pass
    return None


def parse_pdf(data):
    if PdfReader is None:
        raise UnsupportedFile("مكتبة pypdf غير مثبتة.")
    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted:
        try:
            reader.decrypt("")
        except Exception:
            raise UnsupportedFile("الملف محمي بكلمة مرور. أزل الحماية ثم ارفعه مرة أخرى.")
    segments, cache, ocr_pages = [], {"reader": reader}, 0
    for index, page in enumerate(reader.pages):
        try:
            text = (page.extract_text() or "").strip()
        except Exception:
            text = ""
        if len(text) >= MIN_PAGE_TEXT or ocr_pages >= MAX_OCR_PAGES:
            if text:
                segments.append(("text", text, f"صفحة {index + 1}"))
            continue
        image = render_pdf_page(data, index, cache)
        if image:
            ocr_pages += 1
            segments.append(("image", image, f"صفحة {index + 1}"))
        elif text:
            segments.append(("text", text, f"صفحة {index + 1}"))
    return {"kind": "pdf", "count": len(reader.pages), "segments": segments}


def word_pages(xml_bytes):
    """فقرات مستند Word مقسّمة على الصفحات حسب فواصل الصفحات المحفوظة في الملف (إن وُجدت)."""
    root = ET.fromstring(xml_bytes)
    pages, current, breaks = [], [], 0
    for para in root.iter(W_NS + "p"):
        page_break = any(
            el.tag == W_NS + "lastRenderedPageBreak" or (el.tag == W_NS + "br" and el.get(W_NS + "type") == "page")
            for el in para.iter()
        )
        if page_break and current:
            pages.append(current)
            current = []
            breaks += 1
        line = "".join(node.text or "" for node in para.iter(W_NS + "t")).strip()
        if line:
            current.append(line)
    if current:
        pages.append(current)
    return pages, breaks


def parse_word(data):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        pages, breaks = word_pages(archive.read("word/document.xml"))
        lines = [line for page in pages for line in page]
        if breaks:  # أرقام الصفحات معروفة، فنحتفظ بها ليستشهد بها «اسأل ملفك»
            segments = [("text", "\n".join(page), f"صفحة {n}") for n, page in enumerate(pages, 1)]
        else:
            segments = [("text", "\n".join(lines))] if lines else []
        if len(" ".join(lines)) < 50:  # مستند Word عبارة عن صور ممسوحة
            segments += zip_media_images(archive, "word/media/")
    return {"kind": "word", "count": len(pages) if breaks else None, "segments": segments}


def parse_slides(data):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        slides = sorted(
            (n for n in archive.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)),
            key=lambda n: int(re.findall(r"\d+", n)[-1]),
        )
        segments, total = [], 0
        for number, name in enumerate(slides, 1):
            lines = xml_lines(archive.read(name), A_NS + "p", A_NS + "t")
            total += len(" ".join(lines))
            if lines:
                segments.append(("text", f"[الشريحة {number}]\n" + "\n".join(lines), f"الشريحة {number}"))
        if total < 50 * max(1, len(slides)) // 2:  # شرائح معظمها صور
            segments += zip_media_images(archive, "ppt/media/")
    return {"kind": "slides", "count": len(slides), "segments": segments}


def parse_odf(data, ext):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        root = ET.fromstring(archive.read("content.xml"))
        lines = [
            "".join(el.itertext()).strip()
            for el in root.iter()
            if el.tag in (ODF_TEXT_NS + "p", ODF_TEXT_NS + "h")
        ]
        segments = [("text", "\n".join(line for line in lines if line))]
        if len(" ".join(lines)) < 50:
            segments += zip_media_images(archive, "Pictures/")
    kind = {"odt": "word", "odp": "slides", "ods": "sheet"}[ext]
    return {"kind": kind, "count": None, "segments": segments}


def parse_spreadsheet(data):
    try:
        sheets = pd.read_excel(io.BytesIO(data), sheet_name=None)
    except ImportError:
        raise UnsupportedFile("صيغة Excel القديمة (xls) تحتاج مكتبة إضافية؛ احفظ الملف بصيغة xlsx ثم ارفعه.")
    segments = []
    for name, frame in sheets.items():
        frame = frame.dropna(how="all").dropna(axis=1, how="all")
        if not frame.empty:
            body = f"[ورقة: {name}] ({len(frame)} صفاً)\n" + frame.head(300).to_csv(index=False)
            segments.append(("text", body, f"ورقة «{name}»"))
    return {"kind": "sheet", "count": len(sheets), "segments": segments}


def legacy_office_text(data):
    """استخراج تقريبي للنص من ملفات Word/PowerPoint القديمة (doc/ppt)."""
    runs = []
    for offset in (0, 1):
        decoded = data[offset:].decode("utf-16-le", errors="ignore")
        runs += re.findall(r"[\u0600-\u06FFA-Za-z0-9 .,،؛:!?؟()\-«»\"'\n]{25,}", decoded)
    lines = [re.sub(r"\s+", " ", r).strip() for r in runs]
    lines = [line for line in lines if len(line.split()) >= 4]
    if not lines:
        lines = [r.decode("ascii").strip() for r in re.findall(rb"[\x20-\x7E\r\n\t]{40,}", data)]
    return "\n".join(dict.fromkeys(lines))


def rtf_to_text(raw):
    match = re.search(r"\\ansicpg(\d+)", raw)
    codepage = f"cp{match.group(1)}" if match else "cp1252"
    text = re.sub(r"\{\\\*[^{}]*\}", "", raw)
    text = re.sub(r"\\u(-?\d+)\??", lambda m: chr(int(m.group(1)) % 65536), text)
    text = re.sub(
        r"\\'([0-9a-fA-F]{2})", lambda m: bytes([int(m.group(1), 16)]).decode(codepage, "ignore"), text
    )
    text = re.sub(r"\\(par|line)\b ?", "\n", text)
    text = re.sub(r"\\[a-zA-Z]+-?\d* ?", "", text)
    return text.replace("{", "").replace("}", "")


def html_to_text(raw):
    raw = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", raw)
    raw = re.sub(r"(?i)<br\s*/?>|</(p|div|li|h[1-6]|tr)>", "\n", raw)
    text = html.unescape(re.sub(r"<[^>]+>", " ", raw))
    return "\n".join(line.strip() for line in text.splitlines() if line.strip())


def as_image(data):
    try:
        image = Image.open(io.BytesIO(data))
        image.load()
        return image
    except Exception:
        return None


@st.cache_data(show_spinner=False, max_entries=24)
def parse_document(data, filename):
    """يقرأ أي ملف ويعيده كمقاطع نصية أو صور تحتاج OCR."""
    ext = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    if ext in MEDIA_EXTS:
        raise UnsupportedFile(
            "ملفات الصوت والفيديو لا تُقرأ هنا. للتسجيلات الصوتية استخدم صفحة «📝 محضر الاجتماع»، "
            "أو ارفع ملفاً نصياً أو PDF أو صورة."
        )
    if ext in ARCHIVE_EXTS:
        raise UnsupportedFile("الملفات المضغوطة والبرامج غير مدعومة. فك الضغط وارفع الملف نفسه.")
    try:
        if ext == "pdf" or data[:5] == b"%PDF-":
            return parse_pdf(data)
        if ext in ("docx", "docm", "dotx"):
            return parse_word(data)
        if ext in ("pptx", "ppsx", "potx", "pptm"):
            return parse_slides(data)
        if ext in ("xlsx", "xlsm", "xls"):
            return parse_spreadsheet(data)
        if ext in ("odt", "odp", "ods"):
            return parse_odf(data, ext)
        if ext in ("doc", "ppt"):
            kind = "word" if ext == "doc" else "slides"
            return {"kind": kind, "count": None, "segments": [("text", legacy_office_text(data))]}
    except UnsupportedFile:
        raise
    except (zipfile.BadZipFile, KeyError, ET.ParseError):
        raise UnsupportedFile("الملف تالف أو امتداده لا يطابق محتواه.")

    if ext in IMAGE_EXTS or ext in ("heic", "svg"):
        image = as_image(data)
        if image is None:
            raise UnsupportedFile("تعذّر فتح الصورة. جرّب حفظها بصيغة PNG أو JPG.")
        return {"kind": "image", "count": 1, "segments": [("image", image_to_jpeg(image), "الصورة")]}

    text = decode_text_bytes(data) if not looks_binary(data) else None
    if text is None:
        image = as_image(data)  # ملف بلا امتداد معروف لكنه صورة
        if image is not None:
            return {"kind": "image", "count": 1, "segments": [("image", image_to_jpeg(image), "الصورة")]}
        raise UnsupportedFile("نوع هذا الملف غير مدعوم. جرّب PDF أو Word أو PowerPoint أو Excel أو صورة أو ملفاً نصياً.")
    if ext == "rtf" or text.startswith("{\\rtf"):
        text = rtf_to_text(text)
    elif ext in ("html", "htm", "xhtml"):
        text = html_to_text(text)
    elif ext == "json":
        try:
            text = json.dumps(json.loads(text), ensure_ascii=False, indent=2)
        except ValueError:
            pass
    return {"kind": "text", "count": None, "segments": [("text", text)]}


# ---------------- التعرف الضوئي على النصوص (OCR) بدون إنترنت ----------------
@st.cache_resource(show_spinner=False)
def get_ocr_engine():
    from rapidocr import LangRec, ModelType, OCRVersion, RapidOCR

    # نموذج PP-OCRv5 العربي يقرأ العربية والإنجليزية معاً
    return RapidOCR(
        params={
            "Global.log_level": "error",
            "Rec.lang_type": LangRec.ARABIC,
            "Rec.model_type": ModelType.MOBILE,
            "Rec.ocr_version": OCRVersion.PPOCRV5,
        }
    )


# نصوص القوالب الجاهزة (Canva وغيرها) التي لا فائدة منها في التحليل
OCR_JUNK = re.compile(
    r"(?i)lorem|ipsum|dummy text|typesett|keyword\s*\d|type specimen|scrambled|letraset|pagemaker"
    r"|survived not only|leap into electronic|essentially unchanged|printer took|product descriptions"
    r"|^[\W\d_]{0,3}$|^[\W_]*[A-Za-z]{1,3}[\W_]*$"
)


@st.cache_data(show_spinner=False, max_entries=400)
def ocr_image(jpeg_bytes):
    result = get_ocr_engine()(jpeg_bytes)
    pairs = zip(result.txts or (), result.scores or ())
    return "\n".join(
        text.strip() for text, score in pairs if text and score >= 0.5 and not OCR_JUNK.search(text.strip())
    )


def ocr_available():
    try:
        import rapidocr  # noqa: F401

        return True
    except Exception:
        return False


UNIT_WORDS = 220  # طول المقطع عندما لا نعرف أرقام الصفحات
UNIT_MAX_WORDS = 900  # الصفحة الطويلة جداً تُقسم إلى أجزاء بنفس رقمها


def split_units(body, label):
    """مقاطع يمكن الاستشهاد بها: صفحة/شريحة كاملة، أو أجزاء مرقّمة إن لم نعرف الصفحات."""
    words = body.split()
    if not words:
        return []
    if label:
        if len(words) <= UNIT_MAX_WORDS:
            return [{"label": label, "text": body}]
        step = UNIT_MAX_WORDS // 2
        return [{"label": label, "text": " ".join(words[i : i + step])} for i in range(0, len(words), step)]
    return [{"label": None, "text": " ".join(words[i : i + UNIT_WORDS])} for i in range(0, len(words), UNIT_WORDS)]


def document_text(parsed, file_id):
    """يجمع نص الملف ومقاطعه (مع رقم صفحة كل مقطع)، ويقرأ الصفحات المصوّرة بالـ OCR مرة واحدة لكل ملف."""
    cache = st.session_state.setdefault("doc_cache_v2", {})
    if file_id in cache:
        return cache[file_id]

    images = [i for i, seg in enumerate(parsed["segments"]) if seg[0] == "image"]
    ocr_results, ocr_note = {}, None
    if images and not ocr_available():
        ocr_note = "هذا الملف يحتوي صوراً، ومكتبة القراءة الضوئية غير مثبتة. شغّل: python -m pip install -r requirements.txt"
    elif images:
        bar = st.progress(0.0)
        for done, index in enumerate(images):
            label = parsed["segments"][index][2]
            hint = " (أول مرة قد تستغرق دقيقة لتحميل نموذج القراءة)" if done == 0 else ""
            bar.progress(done / len(images), text=f"🔍 جارٍ قراءة {label} بالتعرف الضوئي ({done + 1}/{len(images)}){hint}")
            try:
                ocr_results[index] = ocr_image(parsed["segments"][index][1])
            except Exception as err:
                ocr_note = f"تعذّرت قراءة بعض الصور بالتعرف الضوئي: {err}"
        bar.empty()

    parts, units = [], []
    for index, seg in enumerate(parsed["segments"]):
        if seg[0] == "text":
            body, label = seg[1].strip(), (seg[2] if len(seg) > 2 else None)
            if body:
                parts.append(body)
        else:
            body, label = (ocr_results.get(index) or "").strip(), seg[2]
            if body:
                parts.append(f"[{label}]\n{body}")
        units += split_units(body, label)
    number = 0
    for unit in units:
        if not unit["label"]:
            number += 1
            unit["label"] = f"المقطع {number}"
    text = "\n\n".join(parts).strip()
    result = (text, len(images), ocr_note, units)
    if not ocr_note:
        cache[file_id] = result
    return result


def notebook_prompt(kind, text, filename, n_questions, difficulty):
    if kind == "summary":
        instruction = (
            "اقرأ المستند التالي ثم اكتب **ملخصاً تنفيذياً** احترافياً يتضمن:\n"
            "1. **نظرة عامة**: فقرة قصيرة توضح موضوع المستند وهدفه.\n"
            "2. **أهم النقاط**: من 5 إلى 8 نقاط مركّزة.\n"
            "3. **المفاهيم والمصطلحات الأساسية**: كل مصطلح مع شرح موجز.\n"
            "4. **الخلاصة ونصائح المذاكرة**: كيف يذاكر الطالب هذا المحتوى بفعالية.\n"
            "استخدم عناوين Markdown ونقاطاً واضحة."
        )
    elif kind == "quiz":
        instruction = (
            f"أنشئ **اختباراً سريعاً** من {n_questions} أسئلة بمستوى صعوبة «{difficulty}» مبنياً على المستند فقط:\n"
            "- اجعل معظم الأسئلة اختيار من متعدد بأربعة خيارات (أ، ب، ج، د)، وبعضها صح أو خطأ.\n"
            "- رقّم الأسئلة واكتب كل خيار في سطر مستقل.\n"
            "- بعد الأسئلة أضف قسماً بعنوان **✅ مفتاح الإجابات** مع شرح مختصر لسبب صحة كل إجابة.\n"
            "- ثم أضف قسماً بعنوان **📝 أسئلة مذاكرة مقالية** يحتوي 3 أسئلة للمراجعة العميقة."
        )
    else:
        instruction = (
            "أنشئ **خريطة مفاهيمية نصية** للمستند على شكل قائمة Markdown متداخلة (هرمية):\n"
            "- ابدأ بعنوان من المستوى الثالث يحتوي 🎯 والفكرة الرئيسية للمستند.\n"
            "- المستوى الأول من القائمة: الفروع الرئيسية بخط عريض مع الرمز 🔷.\n"
            "- المستوى الثاني: الأفكار الفرعية مع الرمز 🔹.\n"
            "- المستوى الثالث: التفاصيل والأمثلة مع الرمز ▫️.\n"
            "- بعد الخريطة اكتب قسماً بعنوان **🔗 العلاقات بين المفاهيم** يشرح في 3–5 نقاط كيف ترتبط الفروع ببعضها."
        )
    return (
        f"{instruction}\n\n---\nاسم الملف: {filename}\n"
        f"محتوى المستند:\n<<<\n{text}\n>>>"
    )


# ---------------- الاختبار التفاعلي ----------------
QUIZ_SYSTEM = (
    "أنت فَطِن، مساعد مذاكرة يصنع اختبارات دقيقة من المستندات الدراسية. "
    "اعتمد على محتوى المستند فقط، وتجاهل نصوص القوالب العشوائية مثل Lorem ipsum. "
    "أعد دائماً JSON صالحاً فقط دون أي نص أو تنسيق إضافي."
)
OPTION_PREFIX = re.compile(r"^\s*(?:[أابجده]|[A-Da-d]|\d)\s*[\)\.\-:]\s+")
LETTER_INDEX = {"أ": 0, "ا": 0, "ب": 1, "ج": 2, "د": 3, "a": 0, "b": 1, "c": 2, "d": 3}


def quiz_prompt(text, filename, n_questions, difficulty):
    return (
        f"أنشئ اختباراً من {n_questions} أسئلة بمستوى صعوبة «{difficulty}» مبنياً على محتوى المستند التالي فقط.\n"
        "- اجعل معظم الأسئلة اختيار من متعدد بأربعة خيارات، وسؤالاً أو سؤالين من نوع صح أو خطأ بخيارين: «صح» و«خطأ».\n"
        "- لكل سؤال إجابة صحيحة واحدة فقط تجدها في المستند، والخيارات الخاطئة معقولة وليست سخيفة.\n"
        "- في explanation اكتب جملة قصيرة توضح سبب صحة الإجابة مستشهداً بما ورد في المستند.\n"
        "أعد النتيجة بصيغة JSON فقط بهذا الشكل بالضبط:\n"
        '{"questions": [{"question": "نص السؤال", "options": ["الخيار الأول", "الخيار الثاني", "الخيار الثالث", '
        '"الخيار الرابع"], "answer": 0, "explanation": "سبب صحة الإجابة من المستند"}]}\n'
        "حيث answer هو رقم الخيار الصحيح في القائمة بدءاً من 0.\n\n"
        f"---\nاسم الملف: {filename}\nمحتوى المستند:\n<<<\n{text}\n>>>"
    )


def parse_quiz_json(raw):
    """يستخرج الأسئلة من رد الذكاء الاصطناعي ويتحقق من صحتها (يتحمل الأخطاء الشائعة في التنسيق)."""
    raw = re.sub(r"```(?:json)?", "", raw or "")
    start, end = raw.find("{"), raw.rfind("}")
    if start < 0 or end <= start:
        return None
    data = None
    for blob in (raw[start : end + 1], re.sub(r",\s*([}\]])", r"\1", raw[start : end + 1])):
        try:
            data = json.loads(blob)
            break
        except ValueError:
            continue
    items = data.get("questions") if isinstance(data, dict) else None
    questions = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        question = re.sub(r"\\n|\s+", " ", str(item.get("question") or "")).replace("--", " ")
        question = re.sub(r"\s+", " ", question).strip()
        options = [OPTION_PREFIX.sub("", str(o)).strip() for o in item.get("options") or []]
        options = [o for o in options if o][:4]
        answer = item.get("answer")
        if isinstance(answer, str):
            text = answer.strip()
            if text.isdigit():
                answer = int(text)
            elif text.lower() in LETTER_INDEX:
                answer = LETTER_INDEX[text.lower()]
            else:
                answer = next((i for i, o in enumerate(options) if o == OPTION_PREFIX.sub("", text).strip()), None)
        if isinstance(answer, bool) or not isinstance(answer, int):
            continue
        explanation = str(item.get("explanation") or "").strip()
        # تصحيح احتياطي: إن ذكر الشرح خياراً واحداً بعينه غير المعلَّم عليه، نعتمد ما في الشرح
        mentioned = [i for i, o in enumerate(options) if len(o) >= 3 and o in explanation]
        if len(mentioned) == 1 and mentioned[0] != answer:
            answer = mentioned[0]
        if len(question) < 3 or len(options) < 2 or not 0 <= answer < len(options):
            continue
        questions.append({"question": question, "options": options, "answer": answer, "explanation": explanation})
    return questions or None


def shuffle_quiz(questions, seed):
    """نخلط خيارات أسئلة الاختيار من متعدد حتى لا تكون الإجابة الصحيحة في نفس المكان دائماً."""
    rng = random.Random(seed)
    for q in questions:
        if set(q["options"]) <= {"صح", "خطأ", "صحيح", "خاطئ"}:
            continue
        correct = q["options"][q["answer"]]
        rng.shuffle(q["options"])
        q["answer"] = q["options"].index(correct)
    return questions


def generate_quiz(doc_text, filename, n_questions, difficulty):
    """يطلب الأسئلة من الذكاء الاصطناعي، وإن تعذّر ذلك يصنعها محلياً. يعيد (الأسئلة، المصدر)."""
    seed = hashlib.md5(f"{doc_text[:2000]}{time.time()}".encode("utf-8")).hexdigest()
    contents = [{"role": "user", "parts": [{"text": quiz_prompt(doc_text, filename, n_questions, difficulty)}]}]
    status = st.empty()
    status.markdown("💭 *فَطِن يجهّز أسئلة الاختبار من المستند...*")
    raw = ""
    try:
        for chunk in ai_stream(contents, QUIZ_SYSTEM, 0.3, status, fallback=None):
            raw += chunk
            written = raw.count('"question"')
            if written:
                status.markdown(f"✍️ *فَطِن يكتب السؤال {min(written, n_questions)} من {n_questions}...*")
    except VitaError:
        pass
    status.empty()
    questions = parse_quiz_json(raw)
    if questions:
        return shuffle_quiz(questions[:n_questions], seed), "ai"
    return local_quiz_data(analyze_document(doc_text), n_questions, difficulty, seed), "local"


def submit_quiz(result, doc_name):
    count = len(result["questions"])
    answers = {i: st.session_state.get(f"quiz_{result['id']}_{i}") for i in range(count)}
    score = sum(1 for i, q in enumerate(result["questions"]) if answers[i] == q["answer"])
    result.update(answers=answers, score=score, submitted=True)
    log_activity("📝", f"أنهيت اختباراً عن «{doc_name}»: {score} من {count}")
    if score == count:
        flash("علامة كاملة! أحسنت 🎉", icon="🏆", balloons=True)


def retry_quiz(result):
    result.update(id=hashlib.md5(str(time.time()).encode()).hexdigest()[:8], answers={}, score=None, submitted=False)


def render_quiz(result, doc_name):
    questions = result["questions"]
    if result.get("source") == "local":
        st.caption("⚡ أُنشئ هذا الاختبار محلياً لأن خدمة الذكاء الاصطناعي كانت غير متاحة؛ أعد إنشاءه بعد قليل لأسئلة أدق.")

    if not result.get("submitted"):
        st.caption("اختر إجابة لكل سؤال، ثم اضغط «تقديم الإجابات» في الأسفل لترى نتيجتك.")
        with st.form(f"quiz_form_{result['id']}", border=False):
            for i, q in enumerate(questions):
                html_block(f'<div class="vita-q-title">{i + 1}. {esc(q["question"])}</div>')
                st.radio(
                    f"السؤال {i + 1}",
                    list(range(len(q["options"]))),
                    format_func=lambda j, q=q: f"{QUIZ_LETTERS[j]}) {q['options'][j]}",
                    index=None,
                    key=f"quiz_{result['id']}_{i}",
                    label_visibility="collapsed",
                )
                if i < len(questions) - 1:
                    st.divider()
            submitted = st.form_submit_button("📤 تقديم الإجابات", type="primary")
        if submitted:
            submit_quiz(result, doc_name)
            st.rerun()
        return

    total, score = len(questions), result["score"]
    percent = round(score / total * 100) if total else 0
    if percent >= 90:
        verdict = "🏆 ممتاز! فهمك للمستند رائع"
    elif percent >= 70:
        verdict = "👏 أحسنت، نتيجة جيدة جداً"
    elif percent >= 50:
        verdict = "📘 جيد، راجع الأسئلة الخاطئة"
    else:
        verdict = "💪 تحتاج إلى مراجعة المستند مرة أخرى"
    unanswered = sum(1 for v in result["answers"].values() if v is None)
    html_block(
        '<div class="vita-score">'
        f'<div class="vita-score-num"><span class="vita-ltr">{score} / {total}</span></div>'
        f'<div style="flex:1"><div class="vita-score-verdict">{verdict}</div>'
        f'<div class="vita-muted">نسبة الإجابات الصحيحة {percent}%'
        f'{f" · لم تُجب عن {unanswered}" if unanswered else ""}</div>'
        f'<div class="vita-bar"><span style="width:{percent}%"></span></div></div></div>'
    )
    for i, q in enumerate(questions):
        chosen = result["answers"].get(i)
        state = "skip" if chosen is None else ("ok" if chosen == q["answer"] else "bad")
        badge = {"ok": "✅ إجابة صحيحة", "bad": "❌ إجابة خاطئة", "skip": "⚪ لم تُجب"}[state]
        options = ""
        for j, option in enumerate(q["options"]):
            css, tag = "", ""
            if j == q["answer"]:
                css, tag = "correct", "الإجابة الصحيحة"
            if j == chosen and chosen != q["answer"]:
                css, tag = "wrong", "إجابتك"
            elif j == chosen:
                tag = "إجابتك ✓"
            tag_html = f"<small>{tag}</small>" if tag else ""
            options += f'<div class="vita-opt {css}">{QUIZ_LETTERS[j]}) {esc(option)}{tag_html}</div>'
        explanation = (
            f'<div class="vita-explain">💡 {esc(q["explanation"])}</div>' if q.get("explanation") else ""
        )
        html_block(
            f'<div class="vita-q {state}"><div class="vita-q-head"><span class="vita-q-title">'
            f'{i + 1}. {esc(q["question"])}</span><span class="vita-q-badge">{badge}</span></div>'
            f"{options}{explanation}</div>"
        )
    st.button("🔁 إعادة المحاولة", key=f"quiz_retry_{result['id']}", on_click=retry_quiz, args=(result,))


# ---------------- أدوات مشتركة لردود الذكاء الاصطناعي ----------------
def clean_line(value):
    """سطر نظيف من رد الذكاء الاصطناعي: بلا رموز تعداد أو تنسيق Markdown."""
    text = re.sub(r"^\s*(?:[-*•▪◦]|\d+[.)])\s*", "", str(value or ""))
    text = re.sub(r"[*_`#]+", "", text)
    return re.sub(r"\s+", " ", text).strip()


def extract_json(raw):
    """يستخرج كائن JSON من رد الذكاء الاصطناعي (يتحمل الأسوار ``` والفواصل الزائدة)."""
    raw = re.sub(r"```(?:json)?", "", raw or "")
    start, end = raw.find("{"), raw.rfind("}")
    if start < 0 or end <= start:
        return None
    blob = raw[start : end + 1]
    for candidate in (blob, re.sub(r",\s*([}\]])", r"\1", blob)):
        try:
            data = json.loads(candidate)
        except ValueError:
            continue
        return data if isinstance(data, dict) else None
    return None


def ai_collect(prompt, system, temperature, waiting, progress=None):
    """يجمع رد الذكاء الاصطناعي كاملاً (بدون عرضه) مع رسالة انتظار تتحدث أثناء الكتابة."""
    contents = [{"role": "user", "parts": [{"text": prompt}]}]
    status = st.empty()
    status.markdown(waiting)
    raw = ""
    try:
        for chunk in ai_stream(contents, system, temperature, status, fallback=None):
            raw += chunk
            note = progress(raw) if progress else None
            if note:
                status.markdown(note)
    except VitaError:
        pass
    status.empty()
    return raw


def is_rtl(text):
    return bool(re.search(r"[؀-ۿ]", text or ""))


# ---------------- اسأل ملفك ----------------
ASK_SUGGESTIONS = [
    "ما الفكرة الرئيسية في الملف؟",
    "ما أهم الأرقام والتواريخ المذكورة؟",
    "اشرح لي أصعب جزء في الملف ببساطة",
]
DIGITS_AR = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")


def unit_keys(text):
    keys = (word_key(w) for w in WORD_RE.findall(text))
    return [k for k in keys if len(k) >= 3 and k not in STOP_KEYS]


def rank_units(units, question, budget):
    """يختار مقاطع الملف الأقرب للسؤال (بالكلمات المفتاحية) ضمن حد الأحرف المسموح، مرتبة كما في الملف."""
    if sum(len(u["text"]) for u in units) <= budget:
        return list(range(len(units)))
    wanted = set(unit_keys(question))
    counts = [Counter(unit_keys(u["text"])) for u in units]
    df = Counter(k for c in counts for k in c)
    total = len(units)
    scored = []
    for i, c in enumerate(counts):
        score = sum((1 + math.log(c[k])) * math.log(1 + total / df[k]) for k in wanted if c.get(k))
        if score > 0:
            scored.append((score, i))
    order = [i for _, i in sorted(scored, key=lambda item: (-item[0], item[1]))] or list(range(total))
    chosen, used = [], 0
    for i in order:
        size = len(units[i]["text"])
        if used + size <= budget:
            chosen.append(i)
            used += size
    return sorted(chosen) or [0]


def ask_prompt(units, picked, question, filename):
    blocks = "\n\n".join(f"[{units[i]['label']}]\n{units[i]['text']}" for i in picked)
    return (
        f"مقاطع من الملف «{filename}» (اسم كل مقطع بين القوسين المربعين قبله):\n<<<\n{blocks}\n>>>\n\n"
        f"سؤال المستخدم: {question}\n"
        "أجب من المقاطع أعلاه فقط، واذكر بعد كل معلومة اسم المقطع الذي أخذتها منه بين قوسين، مثل (صفحة 3)."
    )


def local_ask_answer(units, question):
    """بدون ذكاء اصطناعي: أقرب جمل الملف للسؤال مع رقم صفحتها."""
    wanted = set(unit_keys(question))
    found = []
    for order, unit in enumerate(units):
        for sentence in split_sentences(unit["text"]):
            score = len(wanted & set(unit_keys(sentence)))
            if score:
                found.append((-score, order, sentence, unit["label"]))
    if not found:
        return "لم أجد في الملف جزءاً يطابق سؤالك مباشرة. جرّب كلمات من نص الملف نفسه." + LOCAL_NOTE
    lines, seen = ["هذه أقرب الأجزاء في الملف لسؤالك:", ""], set()
    for _, _, sentence, label in sorted(found):
        if sentence in seen:
            continue
        seen.add(sentence)
        lines.append(f"- «{shorten(sentence, 40)}» ({label})")
        if len(seen) == 3:
            break
    return "\n".join(lines) + LOCAL_NOTE


def cited_labels(answer, units):
    """أسماء المقاطع (الصفحات/الشرائح) التي استشهد بها الرد، بترتيبها في الملف."""
    text = (answer or "").translate(DIGITS_AR)
    labels = []
    for unit in units:
        label = unit["label"]
        if label not in labels and re.search(re.escape(label) + r"(?!\d)", text):
            labels.append(label)
    return labels


def sources_html(labels):
    chips = "".join(f'<span class="vita-chip">📄 {esc(label)}</span>' for label in labels)
    return f'<div class="vita-chips vita-sources"><span class="vita-muted">المصادر:</span>{chips}</div>'


def queue_question(file_id, text):
    st.session_state[f"ask_pending_{file_id}"] = text


def render_ask_file(u, doc, units, filename, file_id, budget):
    section_title("💬 اسأل ملفك")
    st.caption("اسأل أي سؤال عن الملف، وفَطِن يجاوبك منه ويذكر لك من أي صفحة أخذ المعلومة.")
    qa = doc.setdefault("qa", [])
    user_avatar = u["profile"].get("avatar_bytes") or u["profile"].get("avatar", "🎓")
    for turn in qa:
        with st.chat_message("user", avatar=user_avatar):
            st.markdown(turn["q"])
        with st.chat_message("assistant", avatar=ASSISTANT_AVATAR):
            st.markdown(tidy_math(turn["a"]))
            if turn.get("sources"):
                html_block(sources_html(turn["sources"]))
    if not qa:
        cols = st.columns(len(ASK_SUGGESTIONS))
        for i, text in enumerate(ASK_SUGGESTIONS):
            cols[i].button(text, key=f"ask_sug_{file_id}_{i}", on_click=queue_question, args=(file_id, text))
    with st.form(f"ask_form_{file_id}", clear_on_submit=True, border=False):
        q_col, b_col = st.columns([5, 1])
        typed = q_col.text_input(
            "سؤالك عن الملف", placeholder="اكتب سؤالك عن الملف هنا...", label_visibility="collapsed"
        )
        sent = b_col.form_submit_button("💬 اسأل", type="primary")
    pending = st.session_state.pop(f"ask_pending_{file_id}", "")
    question = ((typed if sent else "") or pending or "").strip()
    if not question:
        return

    with st.chat_message("user", avatar=user_avatar):
        st.markdown(question)
    with st.chat_message("assistant", avatar=ASSISTANT_AVATAR):
        picked = rank_units(units, question, budget)
        contents = []
        for turn in qa[-3:]:  # آخر الأسئلة تعطي سياقاً للأسئلة المتابِعة
            contents.append({"role": "user", "parts": [{"text": turn["q"]}]})
            contents.append({"role": "model", "parts": [{"text": turn["a"]}]})
        contents.append({"role": "user", "parts": [{"text": ask_prompt(units, picked, question, filename)}]})
        answer, error = stream_answer(
            contents, ASK_SYSTEM, temperature=0.3, fallback=lambda: local_ask_answer(units, question)
        )
    if answer and not error:
        qa.append({"q": question, "a": answer, "sources": cited_labels(answer, units)})
        log_activity("💬", f"سألت الملف «{filename}»: «{question[:40]}»")
        st.rerun()


# ---------------- استمع للملخص ----------------
EMOJI_RE = re.compile(
    "[\U0001F000-\U0001FAFF☀-➿⬀-⯿←-⇿⌀-⏿■-◿️‍⃣]"
)
TTS_MAX_CHARS = 3000


def speech_text(markdown_text):
    """يحوّل نص Markdown إلى كلام صافٍ للقراءة بصوت: بلا رموز تنسيق ولا إيموجي ولا ملاحظات جانبية."""
    text = re.sub(r"```.*?```", " ", markdown_text or "", flags=re.S)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"^\s*>.*$", "", text, flags=re.M)
    text = re.sub(r"^\s*(?:[-*+•]|\d+[.)])\s+", "", text, flags=re.M)
    text = re.sub(r"^\s*-{3,}\s*$", "", text, flags=re.M)
    text = re.sub(r"[#*_`|~>]", " ", text)
    text = EMOJI_RE.sub(" ", text)
    sentences = []
    for line in text.splitlines():
        line = re.sub(r"\s+", " ", line).strip(" :-–")
        if line:
            sentences.append(line if line[-1] in ".!?؟،؛:" else line + ".")
    return " ".join(sentences)


def speech_lang(text):
    arabic = len(re.findall(r"[؀-ۿ]", text))
    latin = len(re.findall(r"[A-Za-z]", text))
    return "ar" if arabic >= latin else "en"


def clip_for_speech(text, limit=TTS_MAX_CHARS):
    if len(text) <= limit:
        return text
    cut = max(text.rfind(mark, 0, limit) for mark in ".؟!")
    return text[: cut + 1] if cut > limit // 2 else text[:limit]


@st.cache_data(show_spinner=False, max_entries=16)
def tts_mp3(text, lang):
    """ملف MP3 للنص بصوت Google (مكتبة gTTS)."""
    from gtts import gTTS

    buffer = io.BytesIO()
    gTTS(text=text, lang=lang).write_to_fp(buffer)
    return buffer.getvalue()


BROWSER_SPEECH_HTML = """
<div dir="rtl" class="row">
  <button id="play">▶️ تشغيل</button><button id="stop">⏹️ إيقاف</button>
  <label>السرعة <select id="rate"><option value="0.85">0.85×</option><option value="1" selected>1×</option>
  <option value="1.2">1.2×</option><option value="1.5">1.5×</option></select></label>
  <span id="msg"></span>
</div>
<style>
  body { margin: 0; background: transparent; color: #e2e8f0; font-family: Tajawal, 'Segoe UI', Tahoma, sans-serif; }
  .row { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; padding: 4px 2px; }
  button { background: #1e293b; color: #e2e8f0; border: 1px solid #334155; border-radius: 10px;
           padding: 8px 14px; font: inherit; font-weight: 700; cursor: pointer; }
  button:hover { border-color: #3b82f6; }
  select { background: #0f172a; color: #e2e8f0; border: 1px solid #334155; border-radius: 8px; padding: 4px; }
  label, #msg { color: #94a3b8; font-size: 14px; }
</style>
<script>
  const TEXT = __TEXT__, LANG = __LANG__;
  const synth = window.speechSynthesis, msg = document.getElementById("msg");
  const voice = () => (synth ? synth.getVoices() : []).find(v => (v.lang || "").toLowerCase().startsWith(LANG.slice(0, 2)));
  document.getElementById("play").onclick = () => {
    if (!synth) { msg.textContent = "المتصفح لا يدعم القراءة الصوتية."; return; }
    synth.cancel();
    const v = voice();
    msg.textContent = v ? "" : "لا يوجد صوت بهذه اللغة في جهازك؛ جرّب متصفحاً آخر.";
    for (const part of TEXT.match(/[^.!؟?]+[.!؟?]*/g) || [TEXT]) {
      const u = new SpeechSynthesisUtterance(part.trim());
      u.lang = LANG; u.rate = parseFloat(document.getElementById("rate").value);
      if (v) u.voice = v;
      synth.speak(u);
    }
  };
  document.getElementById("stop").onclick = () => synth && synth.cancel();
</script>
"""


def browser_speech(text, lang):
    """قراءة بصوت المتصفح نفسه (بديل عندما يتعذر تجهيز ملف MP3)."""
    markup = BROWSER_SPEECH_HTML.replace("__TEXT__", json.dumps(text).replace("</", "<\\/"))
    components.html(markup.replace("__LANG__", json.dumps("ar-SA" if lang == "ar" else "en-US")), height=60)


def render_listen(result, key, base_name):
    """«استمع للملخص»: ملف صوتي للملخص تشغّله أو تنزّله، وصوت المتصفح كبديل."""
    spoken = speech_text(result["text"])
    if not spoken:
        return
    html_block(
        '<div class="vita-listen"><b>🎧 استمع للملخص</b>'
        '<span class="vita-muted">يقرأ لك فَطِن الملخص بصوت واضح، فتسمعه وأنت في الطريق.</span></div>'
    )
    lang = speech_lang(spoken)
    audio = result.get("audio")
    if audio is None:
        if st.button("🎧 شغّل الملخص صوتياً", key=f"listen_{key}", type="primary"):
            with st.spinner("فَطِن يجهّز الصوت..."):
                try:
                    result["audio"] = tts_mp3(clip_for_speech(spoken), lang)
                    result["autoplay"] = True
                except Exception:
                    result["audio"] = b""
            st.rerun()
        return
    if audio:
        st.audio(audio, format="audio/mpeg", autoplay=bool(result.pop("autoplay", False)))
        st.download_button(
            "⬇️ تنزيل الصوت (MP3)",
            data=audio,
            file_name=f"{base_name}_summary.mp3",
            mime="audio/mpeg",
            key=f"listen_dl_{key}",
        )
        return
    st.caption("تعذّر تجهيز ملف الصوت الآن، فاستمع بصوت المتصفح بالأسفل، أو أعد المحاولة بعد قليل.")
    browser_speech(clip_for_speech(spoken, 12000), lang)
    if st.button("🔁 أعد محاولة تجهيز ملف الصوت", key=f"listen_retry_{key}"):
        result.pop("audio", None)
        st.rerun()


# ---------------- من ملف إلى عرض تقديمي ----------------
BRAND_BLUE, BRAND_NAVY, BRAND_SKY = "0B4DBB", "0A2A66", "1767DA"
BRAND_ORANGE, BRAND_INK, BRAND_GRAY = "FB9203", "1F2740", "5A6478"


def slides_prompt(text, filename, n_slides):
    return (
        f"حوّل المستند التالي إلى عرض تقديمي من {n_slides} شرائح محتوى.\n"
        "- لكل شريحة عنوان قصير (2 إلى 6 كلمات) ومن 3 إلى 5 نقاط مختصرة، لا تزيد النقطة عن 14 كلمة.\n"
        "- رتّب الشرائح بتسلسل منطقي: مقدمة، ثم الأفكار الرئيسية، ثم الخلاصة في آخر شريحة.\n"
        "- في notes اكتب ملاحظة للمقدّم من جملتين تساعده يشرح الشريحة.\n"
        "- اكتب بلغة المستند نفسها.\n"
        "أعد النتيجة بصيغة JSON فقط بهذا الشكل:\n"
        '{"title": "عنوان العرض", "subtitle": "سطر قصير يوضح موضوع العرض", '
        '"slides": [{"title": "عنوان الشريحة", "bullets": ["نقطة", "نقطة"], "notes": "ملاحظة للمقدّم"}]}\n\n'
        f"---\nاسم الملف: {filename}\nمحتوى المستند:\n<<<\n{text}\n>>>"
    )


def parse_slides_json(raw, n_slides):
    data = extract_json(raw)
    if not data:
        return None
    slides = []
    for item in data.get("slides") or []:
        if not isinstance(item, dict):
            continue
        title = clean_line(item.get("title"))[:90]
        bullets = [clean_line(b)[:170] for b in item.get("bullets") or item.get("points") or []]
        bullets = [b for b in bullets if b][:6]
        if title and bullets:
            slides.append({"title": title, "bullets": bullets, "notes": clean_line(item.get("notes"))[:700]})
    if len(slides) < 2:
        return None
    return {
        "title": clean_line(data.get("title"))[:100] or "عرض تقديمي",
        "subtitle": clean_line(data.get("subtitle"))[:160],
        "slides": slides[: n_slides + 1],
    }


def local_slides(info, filename, n_slides):
    """عرض بسيط بدون ذكاء اصطناعي: نظرة عامة، شريحة لكل مفهوم رئيسي، ثم الخلاصة."""
    forms, sentences = info["forms"], info["sentences"]
    if len(sentences) < 3 or len(info["keywords"]) < 2:
        return None
    slides = [{"title": "نظرة عامة", "bullets": [shorten(s, 16) for s in sentences[:3]], "notes": ""}]
    used = set(sentences[:3])
    for key in info["keywords"]:
        if len(slides) >= n_slides - 1:
            break
        related = [s for s, keys in zip(sentences, info["sent_keys"]) if key in keys and s not in used][:4]
        if len(related) >= 2:
            used.update(related)
            slides.append({"title": forms[key], "bullets": [shorten(s, 16) for s in related], "notes": ""})
    slides.append({"title": "الخلاصة", "bullets": [shorten(s, 16) for s in top_sentences(info, 4)], "notes": ""})
    title = filename.rsplit(".", 1)[0].replace("_", " ").strip() or "عرض تقديمي"
    return {"title": title, "subtitle": "عرض تقديمي أعدّه فَطِن من الملف", "slides": slides}


def generate_slides(doc_text, filename, n_slides):
    """يطلب الشرائح من الذكاء الاصطناعي، وإن تعذّر ذلك يصنعها محلياً. يعيد (العرض، المصدر)."""

    def progress(raw):
        done = raw.count('"bullets"')
        return f"🖥️ *فَطِن يكتب الشريحة {min(done, n_slides)} من {n_slides}...*" if done else None

    raw = ai_collect(
        slides_prompt(doc_text, filename, n_slides), SLIDES_SYSTEM, 0.4, "💭 *فَطِن يجهّز شرائح العرض من الملف...*", progress
    )
    deck = parse_slides_json(raw, n_slides)
    if deck:
        return deck, "ai"
    return local_slides(analyze_document(doc_text), filename, n_slides), "local"


def slides_markdown(deck, local=False):
    lines = [f"### 🖥️ {deck['title']}"]
    if deck.get("subtitle"):
        lines.append(f"*{deck['subtitle']}*")
    if local:
        lines.append(DOC_LOCAL_NOTE)
    for number, slide in enumerate(deck["slides"], 1):
        lines.append(f"\n**الشريحة {number}: {slide['title']}**")
        lines += [f"- {b}" for b in slide["bullets"]]
        if slide.get("notes"):
            lines.append(f"\n> 🗣️ {slide['notes']}")
    return "\n".join(lines)


def slides_preview_html(deck):
    rtl = is_rtl(deck["title"] + "".join(s["title"] for s in deck["slides"]))
    logo = asset_data_uri("fatin_icon.png")
    logo_img = f'<img src="{logo}" alt="">' if logo else ""
    cards = [
        f'<div class="vs-card vs-cover">{logo_img}<div class="vs-cover-title">{esc(deck["title"])}</div>'
        f'<div class="vs-cover-sub">{esc(deck.get("subtitle", ""))}</div></div>'
    ]
    for number, slide in enumerate(deck["slides"], 1):
        bullets = "".join(f"<li>{esc(b)}</li>" for b in slide["bullets"])
        cards.append(
            f'<div class="vs-card"><div class="vs-head"><span>{esc(slide["title"])}</span><b>{number}</b></div>'
            f"<ul>{bullets}</ul></div>"
        )
    return f'<div class="vs-deck" dir="{"rtl" if rtl else "ltr"}">{"".join(cards)}</div>'


def build_pptx(deck):
    """ملف PowerPoint بتصميم فَطِن: شريحة عنوان، شرائح المحتوى مع ملاحظات المقدّم، ثم شريحة ختام."""
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
    from pptx.oxml.ns import qn
    from pptx.util import Inches, Pt

    rtl = is_rtl(deck["title"] + "".join(b for s in deck["slides"] for b in s["bullets"]))
    side = PP_ALIGN.RIGHT if rtl else PP_ALIGN.LEFT
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    width, height = prs.slide_width, prs.slide_height
    blank = prs.slide_layouts[6]
    logo = os.path.join(ASSETS_DIR, "fatin_logo.png")
    has_logo = os.path.exists(logo)

    def rect(slide, x, y, w, h, color, color2=None):
        shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, x, y, w, h)
        if color2:
            shape.fill.gradient()
            shape.fill.gradient_angle = 35
            stops = shape.fill.gradient_stops
            stops[0].color.rgb, stops[1].color.rgb = RGBColor.from_string(color), RGBColor.from_string(color2)
        else:
            shape.fill.solid()
            shape.fill.fore_color.rgb = RGBColor.from_string(color)
        shape.line.fill.background()
        shape.shadow.inherit = False
        return shape

    def text(slide, x, y, w, h, lines, size, color, bold=False, align=None, anchor=MSO_ANCHOR.TOP, gap=0):
        frame = slide.shapes.add_textbox(x, y, w, h).text_frame
        frame.word_wrap = True
        frame.vertical_anchor = anchor
        for i, line in enumerate(lines):
            para = frame.paragraphs[0] if i == 0 else frame.add_paragraph()
            para.alignment = align if align is not None else side
            if is_rtl(line):
                para._p.get_or_add_pPr().set("rtl", "1")
            if gap:
                para.space_after = Pt(gap)
            run = para.add_run()
            run.text = line
            run.font.size, run.font.bold, run.font.name = Pt(size), bold, "Arial"
            run.font.color.rgb = RGBColor.from_string(color)
            rpr = run._r.get_or_add_rPr()
            rpr.set("lang", "ar-SA" if is_rtl(line) else "en-US")
            rpr.append(rpr.makeelement(qn("a:cs"), {"typeface": "Arial"}))  # خط الحروف العربية
        return frame

    def footer(slide, label):
        if has_logo:
            slide.shapes.add_picture(logo, Inches(0.45) if rtl else width - Inches(0.95), height - Inches(0.78), height=Inches(0.46))
        x = width - Inches(2.2) if rtl else Inches(0.5)
        text(slide, x, height - Inches(0.8), Inches(1.7), Inches(0.5), [label], 12, BRAND_GRAY, anchor=MSO_ANCHOR.MIDDLE)

    def cover(title, subtitle, note):
        slide = prs.slides.add_slide(blank)
        rect(slide, 0, 0, width, height, BRAND_NAVY, BRAND_SKY)
        if has_logo:
            slide.shapes.add_picture(logo, (width - Inches(1.5)) // 2, Inches(1.05), height=Inches(1.5))
        text(slide, Inches(1), Inches(2.85), width - Inches(2), Inches(1.6), [title], 44, "FFFFFF", True,
             PP_ALIGN.CENTER, MSO_ANCHOR.MIDDLE)
        rect(slide, (width - Inches(1.6)) // 2, Inches(4.55), Inches(1.6), Inches(0.07), BRAND_ORANGE)
        if subtitle:
            text(slide, Inches(1.5), Inches(4.8), width - Inches(3), Inches(1), [subtitle], 22, "D6E4FF",
                 align=PP_ALIGN.CENTER)
        text(slide, Inches(1), height - Inches(0.95), width - Inches(2), Inches(0.5), [note], 13, "A9C1F0",
             align=PP_ALIGN.CENTER)

    cover(deck["title"], deck.get("subtitle", ""), "أُعدّ بواسطة فَطِن" if rtl else "Made with Fatin")
    for number, item in enumerate(deck["slides"], 1):
        slide = prs.slides.add_slide(blank)
        rect(slide, 0, 0, width, Inches(1.35), BRAND_BLUE, BRAND_SKY)
        rect(slide, 0, Inches(1.35), width, Inches(0.07), BRAND_ORANGE)
        text(slide, Inches(0.6), Inches(0.15), width - Inches(1.2), Inches(1.05), [item["title"]], 32, "FFFFFF", True,
             anchor=MSO_ANCHOR.MIDDLE)
        chars = sum(len(b) for b in item["bullets"])
        size = 28 if chars <= 140 else 24 if chars <= 260 else 21 if chars <= 380 else 18
        text(slide, Inches(0.9), Inches(1.9), width - Inches(1.8), Inches(4.6), ["• " + b for b in item["bullets"]], size,
             BRAND_INK, gap=12)
        footer(slide, f"{number + 1} / {len(deck['slides']) + 2}")
        if item.get("notes"):
            slide.notes_slide.notes_text_frame.text = item["notes"]
    cover("شكراً لكم" if rtl else "Thank you", deck["title"], "أُعدّ بواسطة فَطِن" if rtl else "Made with Fatin")
    buffer = io.BytesIO()
    prs.save(buffer)
    return buffer.getvalue()


def render_slides(result, base_name, key):
    deck = result["deck"]
    if result.get("source") == "local":
        st.caption("⚡ أُنشئ هذا العرض محلياً لأن خدمة الذكاء الاصطناعي كانت غير متاحة؛ أعد إنشاءه بعد قليل لنتيجة أدق.")
    html_block(slides_preview_html(deck))
    if "pptx" not in result:
        try:
            result["pptx"] = build_pptx(deck)
        except ImportError:
            result["pptx"] = None
    if result["pptx"]:
        st.download_button(
            "⬇️ تنزيل العرض (PowerPoint)",
            data=result["pptx"],
            file_name=f"{base_name}_slides.pptx",
            mime="application/vnd.openxmlformats-officedocument.presentationml.presentation",
            key=f"pptx_{key}",
            type="primary",
        )
    else:
        st.warning("لتنزيل العرض PowerPoint ثبّت المتطلبات: python -m pip install -r requirements.txt", icon="🧩")
    notes = [(n, s["notes"]) for n, s in enumerate(deck["slides"], 1) if s.get("notes")]
    if notes:
        with st.expander("🗣️ ملاحظات المقدّم"):
            for number, note in notes:
                st.markdown(f"**الشريحة {number}:** {note}")


EXTRA_DOC_FEATURES = [
    ("💬 اسأل ملفك", "اسأل أي سؤال عن الملف، واعرف من أي صفحة جاء الجواب"),
    ("🎧 استمع للملخص", "يقرأ لك الملخص بصوت واضح، وتقدر تنزّله MP3"),
]


def page_notebook():
    u = U()
    page_header(
        "📚",
        "مساعد المستندات",
        "مستندات فَطِن",
        "ارفع أي ملف، ودع فَطِن يلخّصه ويحوّله إلى اختبار وخريطة مفاهيمية وعرض تقديمي، واسأله عن أي شيء فيه.",
    )

    uploaded = st.file_uploader(
        "ارفع أي ملف (PDF أو Word أو PowerPoint أو Excel أو صورة أو ملف نصي)",
        type=None,
        key=f"nb_upload_{u['username']}",
        help="الحد الأقصى 25 ميجابايت. الصور وملفات PDF المصوّرة (مثل Canva والمسح الضوئي) تُقرأ بالتعرف الضوئي على النصوص.",
    )

    if uploaded is None:
        cards = [(t["label"], t["desc"]) for t in NOTEBOOK_TASKS.values()] + EXTRA_DOC_FEATURES
        html_block(
            '<div class="vita-card vita-empty"><div class="vita-empty-icon">📄</div>'
            '<div class="vita-section" style="justify-content:center">ابدأ برفع ملف</div>'
            '<div class="vita-muted">يقبل فَطِن ملفات PDF (حتى المصوّرة منها)، Word، PowerPoint، Excel، الصور، '
            "والملفات النصية، ويقرأ النصوص العربية والإنجليزية من الصور تلقائياً.</div>"
            '<div class="vita-feature-row">'
            + "".join(
                f'<div class="vita-card"><b>{esc(label)}</b><div class="vita-muted">{esc(desc)}</div></div>'
                for label, desc in cards
            )
            + "</div></div>"
        )
        render_notebook_history(u)
        return

    data = uploaded.getvalue()
    file_id = hashlib.sha1(data).hexdigest()[:16]
    try:
        parsed = parse_document(data, uploaded.name)
    except UnsupportedFile as err:
        st.warning(str(err), icon="📄")
        return
    except Exception as err:
        st.error(f"تعذّر قراءة الملف: {err}", icon="⚠️")
        return
    text, ocr_count, ocr_note, units = document_text(parsed, file_id)
    if ocr_note:
        st.warning(ocr_note, icon="🔍")
    if not text:
        st.warning(
            "لم نجد أي نص في هذا الملف، حتى بعد القراءة الضوئية. تأكد أن الملف يحتوي كتابة واضحة.", icon="📄"
        )
        return

    doc = u["notebook"].setdefault(
        file_id, {"name": uploaded.name, "results": {}, "uploaded": datetime.now()}
    )
    words = len(text.split())
    doc_limit = MAX_DOC_CHARS if get_api_key() else FREE_MAX_DOC_CHARS
    truncated = len(text) > doc_limit
    icon, kind_label, unit = FILE_KINDS[parsed["kind"]]
    count = parsed["count"]
    count_chip = f'<span class="vita-chip">📑 {count} {unit}</span>' if count and parsed["kind"] != "image" else ""
    ocr_chip = (
        f'<span class="vita-chip">🔍 قراءة ضوئية لـ {ocr_count} {"صورة" if parsed["kind"] != "pdf" else "صفحة"}</span>'
        if ocr_count
        else ""
    )
    html_block(
        '<div class="vita-card"><div class="vita-doc">'
        f'<div class="vita-doc-icon">{icon}</div><div style="flex:1">'
        f'<div class="vita-doc-name"><span class="vita-ltr">{esc(uploaded.name)}</span></div>'
        '<div class="vita-chips" style="margin-top:.4rem">'
        f'<span class="vita-chip">{esc(kind_label)}</span>'
        f"{count_chip}{ocr_chip}"
        f'<span class="vita-chip">🔤 {words:,} كلمة</span>'
        f'<span class="vita-chip">✍️ {len(text):,} حرف</span>'
        f'<span class="vita-chip">{"🟢 تمت معالجته" if file_id in u["processed_files"] else "⚪ جديد"}</span>'
        "</div></div></div></div>"
    )
    if truncated:
        st.info(f"المستند طويل، سيتم تحليل أول {doc_limit:,} حرف منه في الأدوات (و«اسأل ملفك» يبحث في الملف كاملاً).", icon="✂️")

    with st.expander("👁️ معاينة النص المستخرج"):
        html_block(f'<div class="vita-preview">{esc(text[:4000])}{"…" if len(text) > 4000 else ""}</div>')

    section_title("🤖 أدوات فَطِن الذكية")
    o1, o2, o3 = st.columns(3)
    n_questions = o1.slider("عدد أسئلة الاختبار", 3, 15, 5, key="nb_questions")
    difficulty = o2.radio(
        "مستوى الصعوبة", ["سهل", "متوسط", "صعب"], index=1, horizontal=True, key="nb_difficulty"
    )
    n_slides = o3.slider("عدد شرائح العرض", 4, 12, 7, key="nb_slides")

    clicked = None
    for col, (kind, task) in zip(st.columns(len(NOTEBOOK_TASKS)), NOTEBOOK_TASKS.items()):
        with col:
            done_mark = " ✓" if kind in doc["results"] else ""
            if st.button(task["label"] + done_mark, key=f"nb_{kind}", type="primary"):
                clicked = kind
            st.caption(task["desc"])

    view_key = f"nb_view_{file_id}"
    if clicked:
        section_title(f"⏳ فَطِن يعمل على: {NOTEBOOK_TASKS[clicked]['title']}")
        doc_text = text[:doc_limit]
        extra = {}
        if clicked == "quiz":  # اختبار تفاعلي: أسئلة يجيب عنها المستخدم ثم يُصحَّح
            with st.container(border=True):
                questions, source = generate_quiz(doc_text, uploaded.name, n_questions, difficulty)
            if not questions:
                st.warning("المستند قصير جداً لصنع اختبار منه. جرّب ملفاً أطول.", icon="📄")
                result, error = None, True
            else:
                result, error = quiz_markdown(questions, difficulty, source == "local"), None
        elif clicked == "slides":  # عرض تقديمي: شرائح تُعرض هنا وتُنزّل PowerPoint
            with st.container(border=True):
                deck, source = generate_slides(doc_text, uploaded.name, n_slides)
            if not deck:
                st.warning("المستند قصير جداً لصنع عرض منه. جرّب ملفاً أطول.", icon="📄")
                result, error = None, True
            else:
                result, error = slides_markdown(deck, source == "local"), None
                extra = {"deck": deck, "source": source}
        else:
            prompt = notebook_prompt(clicked, doc_text, uploaded.name, n_questions, difficulty)
            with st.container(border=True):
                result, error = stream_answer(
                    [{"role": "user", "parts": [{"text": prompt}]}],
                    NOTEBOOK_SYSTEM,
                    temperature=0.4,
                    fallback=lambda: local_notebook(clicked, doc_text, n_questions, difficulty),
                )
        if result and not error:
            doc["results"][clicked] = {"text": result, "time": datetime.now(), **extra}
            if clicked == "quiz":
                doc["results"]["quiz"].update(questions=questions, source=source, difficulty=difficulty)
                retry_quiz(doc["results"]["quiz"])
            if file_id not in u["processed_files"]:
                u["processed_files"].append(file_id)
                u["stats"]["files"] += 1
                flash("📄 أُضيف الملف إلى عداد الملفات الملخصة في ملفك الشخصي", icon="📄")
            log_activity("📚", f"{NOTEBOOK_TASKS[clicked]['title']} للملف «{uploaded.name}»")
            st.session_state[view_key] = clicked
            st.rerun()

    if doc["results"]:
        section_title("📌 نتائج المستند")
        kinds = [k for k in NOTEBOOK_TASKS if k in doc["results"]]
        if st.session_state.get(view_key) not in kinds:
            st.session_state[view_key] = kinds[-1]
        view = st.radio(
            "عرض النتيجة",
            kinds,
            format_func=lambda k: NOTEBOOK_TASKS[k]["label"],
            horizontal=True,
            key=view_key,
            label_visibility="collapsed",
        )
        result = doc["results"][view]
        base_name = uploaded.name.rsplit(".", 1)[0]
        with st.container(border=True):
            if view == "quiz" and result.get("questions"):
                render_quiz(result, uploaded.name)
            elif view == "slides" and result.get("deck"):
                render_slides(result, base_name, file_id)
            else:
                st.markdown(tidy_math(result["text"]))
                if view == "summary":
                    render_listen(result, file_id, base_name)
        st.download_button(
            "⬇️ تنزيل النتيجة مع مفتاح الإجابات (Markdown)" if view == "quiz" else "⬇️ تنزيل النتيجة (Markdown)",
            data=result["text"].encode("utf-8"),
            file_name=f"{base_name}_{view}.md",
            mime="text/markdown",
            key=f"nb_download_{view}",
        )

    render_ask_file(u, doc, units, uploaded.name, file_id, doc_limit)


def render_notebook_history(u):
    docs = [d for d in u["notebook"].values() if d["results"]]
    if not docs:
        return
    section_title("🗂️ مستنداتك المعالجة")
    for doc in reversed(docs):
        with st.expander(f"📄 {doc['name']} — {len(doc['results'])} نتيجة"):
            kinds = [k for k in NOTEBOOK_TASKS if k in doc["results"]]
            for tab, kind in zip(st.tabs([NOTEBOOK_TASKS[k]["label"] for k in kinds]), kinds):
                with tab:
                    st.markdown(tidy_math(doc["results"][kind]["text"]))


# ==================================================================
# 5) الملف الشخصي والإنتاجية
# ==================================================================
def level_info(stats):
    points = (
        stats["chats"] * 10
        + stats["messages"] * 2
        + stats["files"] * 25
        + stats["pomodoros"] * 20
        + stats["boards"] * 5
        + stats["sheets"] * 5
    )
    current, nxt = LEVELS[0], None
    for i, (threshold, name) in enumerate(LEVELS):
        if points >= threshold:
            current = (threshold, name)
            nxt = LEVELS[i + 1] if i + 1 < len(LEVELS) else None
    if nxt:
        progress = (points - current[0]) / (nxt[0] - current[0])
        hint = f"{nxt[0] - points} نقطة للوصول إلى {nxt[1]}"
    else:
        progress, hint = 1.0, "وصلت لأعلى مستوى! 🎉"
    return points, current[1], progress, hint


def pomo_widget_keys():
    name = st.session_state.current_user
    return f"pomo_mode_{name}", f"pomo_minutes_{name}"


def pomo_apply_mode(mode):
    p = U()["pomo"]
    p["mode"] = mode
    p["duration"] = int(p["minutes"][mode]) * 60
    p["remaining"] = p["duration"]
    p["running"] = False
    p["end_time"] = None


def pomo_remaining(p):
    if p["running"] and p["end_time"]:
        return max(0.0, p["end_time"] - time.time())
    return float(p["remaining"])


def pomo_tick():
    """يعالج انتهاء جلسة البومودورو (يُستدعى في بداية كل تشغيل كامل للتطبيق)."""
    u = U()
    p = u["pomo"]
    if not (p["running"] and p["end_time"] and time.time() >= p["end_time"]):
        return
    finished = p["mode"]
    if finished == "focus":
        u["stats"]["pomodoros"] += 1
        u["stats"]["focus_seconds"] += p["duration"]
        p["history"].append(date.today().isoformat())
        log_activity("🍅", f"أنهيت جلسة تركيز مدتها {p['duration'] // 60} دقيقة")
        flash("أحسنت! أنهيت جلسة تركيز كاملة — خذ استراحة قصيرة.", icon="🎉", balloons=True)
        next_mode = "long" if u["stats"]["pomodoros"] % 4 == 0 else "short"
    else:
        log_activity("☕", "أنهيت استراحة")
        flash("انتهت الاستراحة! جاهز لجلسة تركيز جديدة؟", icon="⏰")
        next_mode = "focus"
    pomo_apply_mode(next_mode)
    mode_key, minutes_key = pomo_widget_keys()
    st.session_state[mode_key] = next_mode
    st.session_state[minutes_key] = int(p["minutes"][next_mode])


def on_pomo_mode_change():
    mode_key, minutes_key = pomo_widget_keys()
    mode = st.session_state[mode_key]
    pomo_apply_mode(mode)
    st.session_state[minutes_key] = int(U()["pomo"]["minutes"][mode])


def on_pomo_minutes_change():
    _, minutes_key = pomo_widget_keys()
    p = U()["pomo"]
    p["minutes"][p["mode"]] = int(st.session_state[minutes_key])
    pomo_apply_mode(p["mode"])


def timer_ring(fraction, color, time_text, label):
    radius = 92
    circumference = 2 * math.pi * radius
    offset = circumference * (1 - max(0.0, min(1.0, fraction)))
    return (
        '<div class="vita-timer"><svg viewBox="0 0 220 220">'
        f'<circle cx="110" cy="110" r="{radius}" stroke="#334155" stroke-width="12" fill="none"/>'
        f'<circle cx="110" cy="110" r="{radius}" stroke="{color}" stroke-width="12" fill="none" '
        f'stroke-linecap="round" stroke-dasharray="{circumference:.2f}" stroke-dashoffset="{offset:.2f}" '
        'transform="rotate(-90 110 110)" style="transition:stroke-dashoffset .9s linear"/></svg>'
        f'<div class="vita-timer-center"><div class="vita-timer-time">{time_text}</div>'
        f'<div class="vita-timer-mode">{esc(label)}</div></div></div>'
    )


def render_pomodoro():
    u = U()
    p = u["pomo"]
    mode_key, minutes_key = pomo_widget_keys()
    st.session_state.setdefault(mode_key, p["mode"])
    st.session_state.setdefault(minutes_key, int(p["minutes"][p["mode"]]))

    section_title("⏱️ مؤقت المذاكرة (Pomodoro)")
    st.radio(
        "نوع الجلسة",
        list(POMO_MODES),
        format_func=lambda k: POMO_MODES[k]["label"],
        horizontal=True,
        key=mode_key,
        on_change=on_pomo_mode_change,
        disabled=p["running"],
        label_visibility="collapsed",
    )
    st.number_input(
        "مدة الجلسة (بالدقائق)",
        min_value=1,
        max_value=120,
        step=1,
        key=minutes_key,
        on_change=on_pomo_minutes_change,
        disabled=p["running"],
    )

    @st.fragment(run_every=1 if p["running"] else None)
    def timer_fragment():
        pomo = U()["pomo"]
        remaining = pomo_remaining(pomo)
        if pomo["running"] and remaining <= 0:
            st.rerun()
        seconds = int(math.ceil(remaining))
        mode = POMO_MODES[pomo["mode"]]
        status = "جارٍ الآن" if pomo["running"] else ("متوقف مؤقتاً" if seconds < pomo["duration"] else "جاهز للبدء")
        html_block(
            timer_ring(
                remaining / pomo["duration"] if pomo["duration"] else 0,
                mode["color"],
                f"{seconds // 60:02d}:{seconds % 60:02d}",
                f"{mode['label']} · {status}",
            )
        )
        c1, c2, c3 = st.columns(3)
        with c1:
            if st.button("▶️ بدء", key="pomo_start", type="primary", disabled=pomo["running"]):
                pomo["running"] = True
                pomo["end_time"] = time.time() + pomo_remaining(pomo)
                if pomo["remaining"] == pomo["duration"]:
                    log_activity("▶️", f"بدأت {mode['label']} لمدة {pomo['duration'] // 60} دقيقة")
                st.rerun()
        with c2:
            if st.button("⏸️ إيقاف", key="pomo_pause", disabled=not pomo["running"]):
                pomo["remaining"] = int(math.ceil(pomo_remaining(pomo)))
                pomo["running"] = False
                pomo["end_time"] = None
                st.rerun()
        with c3:
            if st.button("🔄 إعادة ضبط", key="pomo_reset"):
                pomo_apply_mode(pomo["mode"])
                st.rerun()

    timer_fragment()

    today_count = p["history"].count(date.today().isoformat())
    goal = min(1.0, today_count / DAILY_POMO_GOAL)
    html_block(
        '<div class="vita-card" style="margin-top:.6rem">'
        f'<div style="display:flex;justify-content:space-between"><b>🎯 هدف اليوم</b>'
        f'<span class="vita-muted">{today_count} / {DAILY_POMO_GOAL} جلسات</span></div>'
        f'<div class="vita-bar"><span style="width:{goal * 100:.0f}%"></span></div>'
        f'<small class="vita-muted">إجمالي وقت التركيز: {format_duration(u["stats"]["focus_seconds"])}</small></div>'
    )


def process_avatar(uploaded):
    image = Image.open(uploaded).convert("RGB")
    image = ImageOps.fit(image, (256, 256))
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    data = buffer.getvalue()
    return data, "data:image/png;base64," + base64.b64encode(data).decode("ascii")


def render_profile_editor(u):
    profile = u["profile"]
    with st.expander("✏️ تعديل الملف الشخصي"):
        with st.form("profile_form", border=False):
            name = st.text_input("الاسم", value=profile["name"], max_chars=40)
            major = st.text_input("التخصص / المرحلة الدراسية", value=profile["major"], max_chars=60)
            bio = st.text_area("النبذة الشخصية", value=profile["bio"], max_chars=280, height=110)
            avatar = st.radio(
                "اختر صورتك الرمزية",
                AVATARS,
                index=AVATARS.index(profile["avatar"]) if profile["avatar"] in AVATARS else 0,
                horizontal=True,
            )
            image = st.file_uploader("أو ارفع صورة شخصية", type=["png", "jpg", "jpeg", "webp"])
            remove_image = False
            if profile.get("avatar_img"):
                remove_image = st.checkbox("إزالة الصورة المرفوعة واستخدام الرمز")
            submitted = st.form_submit_button("💾 حفظ التغييرات", type="primary")
        if submitted:
            if not name.strip():
                st.error("الاسم لا يمكن أن يكون فارغاً.", icon="⚠️")
                return
            profile.update({"name": name.strip(), "major": major.strip(), "bio": bio.strip(), "avatar": avatar})
            if remove_image:
                profile["avatar_img"], profile["avatar_bytes"] = None, None
            if image is not None:
                try:
                    profile["avatar_bytes"], profile["avatar_img"] = process_avatar(image)
                except Exception:
                    st.error("تعذّر قراءة الصورة المرفوعة.", icon="⚠️")
                    return
            log_activity("✏️", "حدّثت الملف الشخصي")
            flash("تم حفظ ملفك الشخصي", icon="✨")
            st.rerun()


def render_activity(u):
    section_title("🕒 سجل النشاط")
    items = u["activity"][:12]
    if not items:
        html_block('<div class="vita-card vita-muted">لا يوجد نشاط بعد.</div>')
        return
    rows = "".join(
        f'<div class="vita-tl-item"><div class="vita-tl-icon">{esc(a["icon"])}</div><div>'
        f'<div class="vita-tl-text">{esc(a["text"])}</div>'
        f'<div class="vita-tl-time">{time_ago(a["time"])}</div></div></div>'
        for a in items
    )
    html_block(f'<div class="vita-card">{rows}</div>')


def page_profile():
    u = U()
    profile, stats = u["profile"], u["stats"]
    page_header(
        "👤",
        "الملف الشخصي والإنتاجية",
        "Profile & Productivity",
        "تابع إنجازاتك، عدّل ملفك الشخصي، وركّز في مذاكرتك بمؤقت بومودورو.",
    )

    points, level, progress, hint = level_info(stats)
    major = f'<span class="vita-chip">🎓 {esc(profile["major"])}</span>' if profile["major"] else ""
    html_block(
        '<div class="vita-profile"><div class="vita-cover"></div><div class="vita-profile-body">'
        f'<div class="vita-profile-avatar">{avatar_html(profile, 112)}</div>'
        '<div class="vita-profile-info">'
        f'<div class="vita-profile-name">{esc(profile["name"])}</div>'
        f'<div class="vita-profile-handle"><span class="vita-ltr">@{esc(u["username"])}</span></div>'
        f'<div class="vita-bio">{esc(profile["bio"])}</div>'
        f'<div class="vita-profile-meta">{major}'
        f'<span class="vita-chip">📅 انضم {profile["joined"]:%Y/%m/%d}</span>'
        f'<span class="vita-chip">🔐 {stats["logins"]} تسجيل دخول</span></div></div>'
        '<div class="vita-level">'
        f'<span class="vita-badge">{esc(level)}</span>'
        f'<div class="vita-bar"><span style="width:{progress * 100:.0f}%"></span></div>'
        f"<small>⭐ {points} نقطة · {esc(hint)}</small></div>"
        "</div></div>"
    )

    section_title("📊 لوحة الإحصائيات")
    stat_tiles(
        [
            ("💬", stats["chats"], "المحادثات الجارية", "rgba(139,92,246,.18)"),
            ("📄", stats["files"], "الملفات الملخصة", "rgba(6,182,212,.18)"),
            ("🍅", stats["pomodoros"], "جلسات التركيز", "rgba(239,68,68,.16)"),
            ("⏳", format_duration(stats["focus_seconds"]), "وقت التركيز", "rgba(34,197,94,.16)"),
            ("✉️", stats["messages"], "الرسائل المرسلة", "rgba(245,158,11,.16)"),
        ]
    )

    timer_col, side_col = st.columns([1.15, 1], gap="large")
    with timer_col:
        with st.container(border=True):
            render_pomodoro()
    with side_col:
        render_profile_editor(u)
        render_activity(u)


# ==================================================================
# 5) محضر الاجتماع
# ==================================================================
AUDIO_EXTS = ["mp3", "wav", "m4a", "aac", "ogg", "oga", "opus", "flac", "webm", "mp4"]
AUDIO_MIME = {
    "mp3": "audio/mp3", "wav": "audio/wav", "m4a": "audio/mp4", "mp4": "audio/mp4", "aac": "audio/aac",
    "ogg": "audio/ogg", "oga": "audio/ogg", "opus": "audio/ogg", "flac": "audio/flac", "webm": "audio/webm",
}
INLINE_AUDIO_LIMIT = 18 * 1024 * 1024  # أكبر من هذا يُرفع لـ Gemini كملف
FREE_AUDIO_LIMIT = 10 * 1024 * 1024
FILES_API = "https://generativelanguage.googleapis.com/upload/v1beta/files"
NO_OWNER, NO_DUE = "غير محدد", "—"
TASK_COLS = {"task": "المهمة", "owner": "المسؤول", "due": "الموعد", "done": "تمت"}

TASK_CUES = (
    "سيقوم", "ستقوم", "سوف", "سنقوم", "يجب", "مطلوب", "يتولى", "تتولى", "مسؤول", "مسؤولة", "متابعة", "تجهيز",
    "إعداد", "اعداد", "إرسال", "ارسال", "تحديث", "مراجعة", "حجز", "التواصل", "لازم", "بيجهز", "بيرسل", "بتجهز",
    "بترسل", "بيكلم", "بتكلم", "يرسل", "ترسل", "يجهز", "تجهز", "سأتواصل", "سأرسل", "سأجهز", "سأكلم", "سأحجز",
    "سأتابع", "سأراجع", "سأكتب", "يتواصل", "تتواصل", "بيتواصل", "بتتواصل", "todo", "action item", " will ",
)
DECISION_CUES = (
    "تقرر", "قررنا", "اتفقنا", "تم الاتفاق", "اتفق", "قرار", "وافق", "اعتماد", "تمت الموافقة", "decided", "agreed",
)
OWNER_RE = re.compile(
    r"(?:على|يتولاها|تتولاها|مسؤولية)\s+([^\s،,.:؛]{2,20})"
    r"|([^\s،,.:؛]{2,20})\s+(?:سيقوم|ستقوم|سوف|بيجهز|بيرسل|بتجهز|بترسل|يتولى|تتولى|مسؤول|مسؤولة)"
)
DUE_RE = re.compile(
    r"(?:قبل|يوم|بحلول|موعد|حتى|خلال)\s+[^\s،,.؛]+(?:\s+(?:الجاي|القادم|القادمة|المقبل|المقبلة))?"
    r"|بكرة|بكره|غداً|غدا|الأسبوع\s+(?:الجاي|القادم|المقبل)|نهاية\s+(?:الأسبوع|الشهر)"
    r"|\d{1,2}\s*[/-]\s*\d{1,2}(?:\s*[/-]\s*\d{2,4})?"
)


# ---------------- من التسجيل إلى نص ----------------
def compress_audio(data, ext):
    """يحوّل التسجيل إلى MP3 أحادي خفيف (16 كيلوهرتز) عبر ffmpeg إن وُجد، فيصغر حجمه كثيراً."""
    exe = shutil.which("ffmpeg")
    if not exe:
        return data, ext
    try:
        with tempfile.TemporaryDirectory() as folder:
            src, dst = os.path.join(folder, "in." + ext), os.path.join(folder, "out.mp3")
            with open(src, "wb") as fh:
                fh.write(data)
            done = subprocess.run(
                [exe, "-loglevel", "error", "-y", "-i", src, "-vn", "-ac", "1", "-ar", "16000", "-b:a", "32k", dst],
                capture_output=True, timeout=600,
            )
            if done.returncode == 0 and os.path.getsize(dst) > 0:
                with open(dst, "rb") as fh:
                    return fh.read(), "mp3"
    except Exception:
        pass
    return data, ext


def gemini_upload(data, mime):
    """يرفع ملفاً كبيراً إلى Gemini (Files API) ويعيد رابطه بعد اكتمال معالجته."""
    key = get_api_key()
    start = requests.post(
        FILES_API,
        headers={
            "x-goog-api-key": key,
            "X-Goog-Upload-Protocol": "resumable",
            "X-Goog-Upload-Command": "start",
            "X-Goog-Upload-Header-Content-Length": str(len(data)),
            "X-Goog-Upload-Header-Content-Type": mime,
            "Content-Type": "application/json",
        },
        json={"file": {"display_name": "fatin-meeting"}},
        timeout=30,
    )
    url = start.headers.get("x-goog-upload-url")
    if start.status_code != 200 or not url:
        raise VitaError(api_error_message(start))
    done = requests.post(
        url,
        headers={"Content-Length": str(len(data)), "X-Goog-Upload-Offset": "0", "X-Goog-Upload-Command": "upload, finalize"},
        data=data,
        timeout=(10, 600),
    )
    info = (done.json() if done.status_code == 200 else {}).get("file") or {}
    for _ in range(90):  # ننتظر حتى يجهز الملف للاستخدام
        if info.get("state") in (None, "ACTIVE", "FAILED"):
            break
        time.sleep(2)
        info = requests.get(f"{API_BASE.rsplit('/', 1)[0]}/{info['name']}", headers={"x-goog-api-key": key}, timeout=20).json()
    if not info.get("uri") or info.get("state") == "FAILED":
        raise VitaError("تعذّر رفع التسجيل إلى Gemini. جرّب تسجيلاً أقصر.")
    return info["uri"]


def gemini_generate(parts, system_instruction, temperature=0.2):
    """طلب واحد غير متدفق إلى Gemini (للملفات الصوتية)."""
    payload = {
        "contents": [{"role": "user", "parts": parts}],
        "systemInstruction": {"parts": [{"text": system_instruction}]},
        "generationConfig": {"temperature": temperature},
    }
    headers = {"x-goog-api-key": get_api_key(), "Content-Type": "application/json"}
    for model in model_candidates():
        resp = requests.post(f"{API_BASE}/{model}:generateContent", headers=headers, json=payload, timeout=(10, 600))
        if resp.status_code == 404:
            continue
        if resp.status_code != 200:
            raise VitaError(api_error_message(resp))
        st.session_state.active_model = model
        candidates = resp.json().get("candidates") or []
        parts_out = [p for c in candidates for p in (c.get("content") or {}).get("parts") or [] if not p.get("thought")]
        return "".join(p.get("text", "") for p in parts_out).strip()
    raise VitaError("لم يتم العثور على نموذج متاح من Gemini.")


def free_transcribe(data, ext):
    """محاولة مجانية بدون مفتاح لتحويل الصوت إلى نص (قد لا تتوفر دائماً)."""
    if ext not in ("mp3", "wav") or len(data) > FREE_AUDIO_LIMIT:
        return None
    content = [
        {"type": "text", "text": TRANSCRIBE_PROMPT},
        {"type": "input_audio", "input_audio": {"data": base64.b64encode(data).decode("ascii"), "format": ext}},
    ]
    payload = {"model": "openai-audio", "messages": [{"role": "user", "content": content}]}
    resp = requests.post(FREE_API_URL, json=payload, timeout=(10, 240))
    if resp.status_code != 200:
        return None
    try:
        return (resp.json()["choices"][0]["message"]["content"] or "").strip() or None
    except (ValueError, KeyError, IndexError, TypeError):
        return None


def transcribe_audio(data, filename):
    """تسجيل صوتي ← نص. يعيد (النص، رسالة الخطأ)."""
    ext = filename.lower().rsplit(".", 1)[-1] if "." in filename else "wav"
    data, ext = compress_audio(data, ext)
    error = None
    if get_api_key():
        try:
            mime = AUDIO_MIME.get(ext, "audio/" + ext)
            if len(data) <= INLINE_AUDIO_LIMIT:
                part = {"inline_data": {"mime_type": mime, "data": base64.b64encode(data).decode("ascii")}}
            else:
                part = {"file_data": {"mime_type": mime, "file_uri": gemini_upload(data, mime)}}
            text = gemini_generate([part, {"text": TRANSCRIBE_PROMPT}], TRANSCRIBE_SYSTEM)
            if text:
                return text, None
        except VitaError as err:
            error = str(err)
        except requests.exceptions.RequestException:
            error = "انقطع الاتصال أثناء رفع التسجيل. حاول مرة أخرى."
    try:
        text = free_transcribe(data, ext)
        if text:
            return text, None
    except requests.exceptions.RequestException:
        pass
    if not error:
        error = "تعذّر تحويل التسجيل إلى نص الآن. اكتب الملاحظات نصاً، أو أعد المحاولة بعد قليل."
        if not get_api_key():
            error += " (تحويل التسجيلات يعمل بأفضل شكل عند إضافة مفتاح Gemini على الخادم.)"
    return None, error


# ---------------- من الملاحظات إلى محضر ----------------
def minutes_prompt(notes, title, people, when):
    names = "، ".join(people) if people else "غير مذكورين (استنتجهم من النص إن أمكن)"
    return (
        "حوّل ملاحظات الاجتماع التالية إلى محضر اجتماع منظم:\n"
        "- summary: من 3 إلى 8 نقاط قصيرة تلخص أهم ما نوقش.\n"
        "- decisions: القرارات التي اتُّفق عليها (قائمة فارغة إذا لا يوجد).\n"
        "- tasks: كل مهمة مطلوبة بصياغة فعل واضح، ولكل مهمة owner (المسؤول عنها كما ورد في النص أو من الحضور، "
        f"وإذا لم يتضح فاكتب «{NO_OWNER}») و due (الموعد إذا ذُكر، وإلا اكتب «{NO_DUE}»).\n"
        "- اكتب بلغة الملاحظات نفسها، ولا تخترع شيئاً غير مذكور.\n"
        "أعد النتيجة بصيغة JSON فقط بهذا الشكل:\n"
        '{"title": "عنوان الاجتماع", "summary": ["نقطة"], "decisions": ["قرار"], '
        '"tasks": [{"task": "المهمة", "owner": "المسؤول", "due": "الموعد"}]}\n\n'
        f"---\nعنوان الاجتماع: {title or 'غير محدد'}\nالتاريخ: {when}\nالحضور: {names}\n"
        f"الملاحظات أو نص التسجيل:\n<<<\n{notes}\n>>>"
    )


def parse_minutes_json(raw):
    data = extract_json(raw)
    if not data:
        return None
    summary = [clean_line(x) for x in data.get("summary") or [] if clean_line(x)]
    decisions = [clean_line(x) for x in data.get("decisions") or [] if clean_line(x)]
    tasks = []
    for item in data.get("tasks") or []:
        if isinstance(item, dict) and clean_line(item.get("task")):
            tasks.append({
                "task": clean_line(item.get("task")),
                "owner": clean_line(item.get("owner")) or NO_OWNER,
                "due": clean_line(item.get("due")) or NO_DUE,
                "done": False,
            })
        elif isinstance(item, str) and clean_line(item):
            tasks.append({"task": clean_line(item), "owner": NO_OWNER, "due": NO_DUE, "done": False})
    if not (summary or decisions or tasks):
        return None
    return {"title": clean_line(data.get("title")), "summary": summary, "decisions": decisions, "tasks": tasks}


def guess_owner(line, people):
    norm = normalize_ar(line)
    for person in people:
        if normalize_ar(person) in norm:
            return person
    match = OWNER_RE.search(line)
    speaker = re.match(r"^\s*([^\s:،]{2,20})\s*:", line)
    candidates = ([match.group(1) or match.group(2)] if match else []) + ([speaker.group(1)] if speaker else [])
    for candidate in candidates:
        if candidate and word_key(candidate) not in STOP_KEYS and not candidate.isdigit():
            return candidate
    return NO_OWNER


def local_minutes(notes, title, people):
    """محضر بدون ذكاء اصطناعي: يفرز الأسطر إلى نقاط وقرارات ومهام ويحاول تحديد المسؤول والموعد."""
    lines = [re.sub(r"^\s*(?:[-*•▪◦–]|\d+[.)])\s*", "", part).strip() for part in re.split(r"[\r\n]+|(?<=[.!؟?])\s+", notes)]
    summary, decisions, tasks = [], [], []
    for line in (line for line in lines if len(line.split()) >= 2):
        norm = normalize_ar(f" {line} ")
        if any(normalize_ar(cue) in norm for cue in DECISION_CUES):
            decisions.append(shorten(line, 40))
        elif any(normalize_ar(cue) in norm for cue in TASK_CUES):
            due = DUE_RE.search(line)
            tasks.append({"task": shorten(line, 30), "owner": guess_owner(line, people),
                          "due": due.group(0) if due else NO_DUE, "done": False})
        else:
            summary.append(shorten(line, 40))
    if len(summary) > 8:
        summary = top_sentences(analyze_document("\n".join(summary)), 8) or summary[:8]
    return {"title": title, "summary": summary, "decisions": decisions, "tasks": tasks}


def generate_minutes(notes, title, people, when):
    raw = ai_collect(
        minutes_prompt(notes, title, people, when), MINUTES_SYSTEM, 0.3, "💭 *فَطِن يكتب محضر الاجتماع...*",
        lambda raw: "🗂️ *فَطِن يحدد المهام والمسؤولين...*" if '"tasks"' in raw else None,
    )
    minutes = parse_minutes_json(raw)
    if minutes:
        return minutes, "ai"
    return local_minutes(notes, title, people), "local"


# ---------------- عرض المحضر وتنزيله ----------------
def blank_cell(value):
    return value is None or (isinstance(value, float) and math.isnan(value)) or str(value).strip() in ("", "nan", "None")


def tasks_frame(tasks):
    rows = [
        {TASK_COLS["task"]: t.get("task", ""), TASK_COLS["owner"]: t.get("owner") or NO_OWNER,
         TASK_COLS["due"]: t.get("due") or NO_DUE, TASK_COLS["done"]: bool(t.get("done"))}
        for t in tasks
    ]
    frame = pd.DataFrame(rows, columns=list(TASK_COLS.values()))
    frame[TASK_COLS["done"]] = frame[TASK_COLS["done"]].astype(bool)
    return frame


def frame_tasks(frame):
    tasks = []
    for _, row in frame.iterrows():
        task = row.get(TASK_COLS["task"])
        if blank_cell(task):
            continue
        owner, due, done = row.get(TASK_COLS["owner"]), row.get(TASK_COLS["due"]), row.get(TASK_COLS["done"])
        tasks.append({
            "task": str(task).strip(),
            "owner": NO_OWNER if blank_cell(owner) else str(owner).strip(),
            "due": NO_DUE if blank_cell(due) else str(due).strip(),
            "done": False if blank_cell(done) else bool(done),
        })
    return tasks


def find_meeting(meeting_id):
    return next((m for m in U().get("meetings", []) if m["id"] == meeting_id), None)


def apply_task_edits(meeting_id):
    """يحفظ تعديلات جدول المهام فور حدوثها (تعديل، إضافة، حذف)."""
    m = find_meeting(meeting_id)
    if m is None:
        return
    state = st.session_state.get(f"mt_tasks_{meeting_id}_{m['v']}") or {}
    frame = tasks_frame(m["tasks"])
    for row, changes in (state.get("edited_rows") or {}).items():
        for column, value in changes.items():
            if column in frame.columns:
                frame.at[int(row), column] = value
    deleted = [int(i) for i in state.get("deleted_rows") or []]
    if deleted:
        frame = frame.drop(index=deleted)
    added = [{k: v for k, v in row.items() if k in frame.columns} for row in state.get("added_rows") or []]
    if added:
        frame = pd.concat([frame, pd.DataFrame(added)], ignore_index=True)
    m["tasks"] = frame_tasks(frame)
    m["v"] += 1


def list_card(title, items, empty):
    body = "<ul>" + "".join(f"<li>{esc(x)}</li>" for x in items) + "</ul>" if items else f'<div class="vita-muted">{esc(empty)}</div>'
    return f'<div class="vita-card vita-list-card"><div class="vita-section">{esc(title)}</div>{body}</div>'


def minutes_markdown(m):
    def cell(value):
        return str(value).replace("|", "/")

    lines = [f"# 📝 محضر اجتماع: {m['title']}", f"**📅 التاريخ:** {date_label(m['date'])}"]
    if m["people"]:
        lines.append(f"**👥 الحضور:** {'، '.join(m['people'])}")
    lines += ["", "## 📌 النقاط الرئيسية"] + [f"- {x}" for x in m["summary"] or ["لم تُسجَّل نقاط."]]
    lines += ["", "## ✅ القرارات"] + [f"- {x}" for x in m["decisions"] or ["لا توجد قرارات مسجلة."]]
    lines += ["", "## 🗂️ المهام", "", "| المهمة | المسؤول | الموعد | الحالة |", "|---|---|---|---|"]
    lines += [
        f"| {cell(t['task'])} | {cell(t['owner'])} | {cell(t['due'])} | {'✅ تمت' if t['done'] else '⏳ قيد التنفيذ'} |"
        for t in m["tasks"]
    ] or ["| لا توجد مهام | | | |"]
    return "\n".join(lines)


def minutes_docx(m):
    """محضر الاجتماع كملف Word يُقرأ من اليمين لليسار."""
    from docx import Document
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt, RGBColor

    after_bidi = {qn("w:" + tag) for tag in (
        "adjustRightInd", "snapToGrid", "spacing", "ind", "contextualSpacing", "mirrorIndents", "suppressOverlap",
        "jc", "textDirection", "textAlignment", "textboxTightWrap", "outlineLvl", "divId", "cnfStyle", "rPr",
        "sectPr", "pPrChange",
    )}

    def write(paragraph, text, size=12, bold=False, color=BRAND_INK, pad=0):
        ppr = paragraph._p.get_or_add_pPr()
        if is_rtl(text) or not re.search(r"[A-Za-z]", text):  # فقرة من اليمين لليسار (w:bidi بترتيبه الصحيح)
            bidi = OxmlElement("w:bidi")
            later = next((child for child in ppr if child.tag in after_bidi), None)
            if later is None:
                ppr.append(bidi)
            else:
                later.addprevious(bidi)
        run = paragraph.add_run(text)
        run.font.size, run.font.bold, run.font.cs_bold = Pt(size), bold, bold
        run.font.color.rgb = RGBColor.from_string(color)
        run.font.rtl = is_rtl(text)
        rpr = run._r.get_or_add_rPr()
        fonts = rpr.get_or_add_rFonts()
        for attr in ("w:ascii", "w:hAnsi", "w:cs"):
            fonts.set(qn(attr), "Arial")
        size_cs = OxmlElement("w:szCs")
        size_cs.set(qn("w:val"), str(int(size * 2)))
        rpr.find(qn("w:sz")).addnext(size_cs)
        if pad:
            paragraph.paragraph_format.space_before = paragraph.paragraph_format.space_after = Pt(pad)
        return paragraph

    doc = Document()
    for section in doc.sections:
        section.left_margin = section.right_margin = Pt(64)
    write(doc.add_paragraph(), f"محضر اجتماع: {m['title']}", 20, True, BRAND_BLUE)
    meta = f"التاريخ: {date_label(m['date'])}" + (f"    |    الحضور: {'، '.join(m['people'])}" if m["people"] else "")
    write(doc.add_paragraph(), meta, 11, color=BRAND_GRAY)
    for heading, items, empty in (
        ("النقاط الرئيسية", m["summary"], "لم تُسجَّل نقاط."),
        ("القرارات", m["decisions"], "لا توجد قرارات مسجلة."),
    ):
        write(doc.add_paragraph(), heading, 15, True, BRAND_BLUE)
        for item in items or [empty]:
            write(doc.add_paragraph(), "• " + item, 12)
    write(doc.add_paragraph(), "المهام والمسؤولون", 15, True, BRAND_BLUE)
    table = doc.add_table(rows=1, cols=4)
    table.style = "Table Grid"
    table._tbl.tblPr.get_or_add_bidiVisual()  # أول عمود على اليمين
    for cell, title in zip(table.rows[0].cells, ("المهمة", "المسؤول", "الموعد", "الحالة")):
        shade = OxmlElement("w:shd")
        shade.set(qn("w:val"), "clear")
        shade.set(qn("w:color"), "auto")
        shade.set(qn("w:fill"), BRAND_BLUE)
        cell._tc.get_or_add_tcPr().append(shade)
        write(cell.paragraphs[0], title, 12, True, "FFFFFF", pad=4)
    for task in m["tasks"]:
        values = (task["task"], task["owner"], task["due"], "تمت ✓" if task["done"] else "قيد التنفيذ")
        for cell, value in zip(table.add_row().cells, values):
            write(cell.paragraphs[0], value, 11, pad=4)
    write(doc.add_paragraph(), "", 8)
    write(doc.add_paragraph(), "أُعدّ هذا المحضر بواسطة فَطِن", 9, color=BRAND_GRAY)
    buffer = io.BytesIO()
    doc.save(buffer)
    return buffer.getvalue()


def render_minutes(m):
    chips = f'<span class="vita-chip">📅 {esc(date_label(m["date"]))}</span>'
    chips += "".join(f'<span class="vita-chip">👤 {esc(p)}</span>' for p in m["people"])
    open_tasks = sum(1 for t in m["tasks"] if not t["done"])
    chips += f'<span class="vita-chip">🗂️ {len(m["tasks"])} مهام · {open_tasks} قيد التنفيذ</span>'
    html_block(
        f'<div class="vita-card"><div class="vita-minutes-title">📝 {esc(m["title"])}</div>'
        f'<div class="vita-chips">{chips}</div></div>'
    )
    if m.get("source") == "local":
        st.caption("⚡ كُتب هذا المحضر محلياً لأن خدمة الذكاء الاصطناعي كانت غير متاحة؛ أعد إنشاءه بعد قليل لنتيجة أدق.")
    left, right = st.columns(2)
    with left:
        html_block(list_card("📌 النقاط الرئيسية", m["summary"], "لم تُسجَّل نقاط."))
    with right:
        html_block(list_card("✅ القرارات", m["decisions"], "لا توجد قرارات مسجلة."))

    section_title("🗂️ المهام والمسؤولون")
    st.caption("عدّل أي مهمة أو مسؤولها أو موعدها مباشرة، وأضف مهمة من الصف الأخير (+)، وعلّم المنجز منها.")
    if m["people"]:
        owners = list(dict.fromkeys([*m["people"], *(t["owner"] for t in m["tasks"]), NO_OWNER]))
        owner_col = st.column_config.SelectboxColumn(TASK_COLS["owner"], options=owners, default=NO_OWNER, width="small")
    else:
        owner_col = st.column_config.TextColumn(TASK_COLS["owner"], default=NO_OWNER, width="small")
    st.data_editor(
        tasks_frame(m["tasks"]),
        key=f"mt_tasks_{m['id']}_{m['v']}",
        num_rows="dynamic",
        hide_index=True,
        column_config={
            TASK_COLS["task"]: st.column_config.TextColumn(TASK_COLS["task"], width="large", default=""),
            TASK_COLS["owner"]: owner_col,
            TASK_COLS["due"]: st.column_config.TextColumn(TASK_COLS["due"], width="small", default=NO_DUE),
            TASK_COLS["done"]: st.column_config.CheckboxColumn(TASK_COLS["done"], width="small", default=False),
        },
        # الجدول يُرسم من اليسار لليمين، لذا نعكس ترتيب الأعمدة ليُقرأ من اليمين كالعربية
        column_order=list(reversed(list(TASK_COLS.values()))),
        on_change=apply_task_edits,
        args=(m["id"],),
        **stretch_kwargs(st.data_editor),
    )
    name = re.sub(r"[\\/:*?\"<>|]+", " ", m["title"]).strip() or "meeting"
    d1, d2, d3 = st.columns(3)
    try:
        d1.download_button("⬇️ المحضر (Word)", data=minutes_docx(m), file_name=f"{name}.docx", key=f"mt_docx_{m['id']}",
                           mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document", type="primary")
    except ImportError:
        d1.caption("لتنزيل Word ثبّت المتطلبات: python -m pip install -r requirements.txt")
    d2.download_button("⬇️ المحضر (Markdown)", data=minutes_markdown(m).encode("utf-8"), file_name=f"{name}.md",
                       mime="text/markdown", key=f"mt_md_{m['id']}")
    d3.download_button("⬇️ المهام (CSV)", data=tasks_frame(m["tasks"]).to_csv(index=False).encode("utf-8-sig"),
                       file_name=f"{name}_tasks.csv", mime="text/csv", key=f"mt_csv_{m['id']}")
    if m.get("transcript"):
        with st.expander("🎙️ نص التسجيل"):
            html_block(f'<div class="vita-preview">{esc(m["transcript"])}</div>')


def create_minutes(u, title, when, people_raw, notes, note_file, audio):
    people = [p.strip() for p in re.split(r"[،,;؛\n]+", people_raw or "") if p.strip()][:30]
    parts, transcript = [], None
    if notes and notes.strip():
        parts.append(notes.strip())
    if note_file is not None:
        if note_file.name.lower().rsplit(".", 1)[-1] in AUDIO_EXTS and audio is None:
            audio = note_file  # ملف صوتي رُفع في خانة الملفات
        else:
            data = note_file.getvalue()
            try:
                parsed = parse_document(data, note_file.name)
                file_text, _, ocr_note, _ = document_text(parsed, hashlib.sha1(data).hexdigest()[:16])
                if ocr_note:
                    st.warning(ocr_note, icon="🔍")
                if file_text:
                    parts.append(file_text)
            except UnsupportedFile as err:
                st.warning(str(err), icon="📄")
            except Exception as err:
                st.error(f"تعذّر قراءة الملف: {err}", icon="⚠️")
    if audio is not None:
        with st.spinner("🎙️ فَطِن يحوّل التسجيل إلى نص..."):
            transcript, error = transcribe_audio(audio.getvalue(), getattr(audio, "name", "") or "recording.wav")
        if transcript:
            parts.append(transcript)
        else:
            st.warning(error, icon="🎙️")
    if not parts:
        if audio is None:
            st.warning("اكتب ملاحظات الاجتماع، أو ارفع ملفاً أو تسجيلاً صوتياً أولاً.", icon="📝")
        return
    limit = MAX_DOC_CHARS if get_api_key() else FREE_MAX_DOC_CHARS
    with st.container(border=True):
        minutes, source = generate_minutes("\n\n".join(parts)[:limit], title, people, when.isoformat())
    record = {
        "id": hashlib.md5(f"{time.time()}{title}".encode("utf-8")).hexdigest()[:8],
        "title": title.strip() or minutes.get("title") or f"اجتماع {when:%d/%m/%Y}",
        "date": when.isoformat(),
        "people": people,
        "summary": minutes["summary"],
        "decisions": minutes["decisions"],
        "tasks": minutes["tasks"],
        "transcript": transcript,
        "source": source,
        "v": 0,
        "created": datetime.now(),
    }
    u["meetings"].insert(0, record)
    del u["meetings"][20:]
    log_activity("📝", f"أنشأت محضر اجتماع: «{record['title']}»")
    flash("تم تجهيز محضر الاجتماع", icon="📝")
    st.rerun()


def page_meeting():
    u = U()
    meetings = u.setdefault("meetings", [])
    page_header(
        "📝",
        "محضر الاجتماع",
        "Meeting Minutes",
        "حوّل ملاحظات الاجتماع أو تسجيله إلى نقاط وقرارات ومهام، مع تحديد المسؤول عن كل مهمة.",
    )
    with st.container(border=True):
        c1, c2 = st.columns([2, 1])
        title = c1.text_input("عنوان الاجتماع (اختياري)", key="mt_title", placeholder="مثال: اجتماع فريق المشروع")
        when = c2.date_input("تاريخ الاجتماع", value=date.today(), key="mt_date", format="DD/MM/YYYY")
        people_raw = st.text_input(
            "الحضور (اختياري)",
            key="mt_people",
            placeholder="مثال: سارة، أحمد، مريم",
            help="أسماء الحضور تساعد فَطِن يحدد المسؤول عن كل مهمة بدقة.",
        )
        tab_notes, tab_file, tab_audio = st.tabs(["✍️ الملاحظات", "📎 ملف", "🎙️ تسجيل صوتي"])
        with tab_notes:
            notes = st.text_area(
                "ملاحظات الاجتماع",
                key="mt_notes",
                height=210,
                label_visibility="collapsed",
                placeholder="اكتب أو الصق ملاحظات الاجتماع هنا...\nمثال: اتفقنا على إطلاق الموقع الشهر الجاي، "
                "وأحمد بيجهز التقرير قبل الخميس.",
            )
        with tab_file:
            note_file = st.file_uploader("ملف الملاحظات (Word أو PDF أو نص أو صورة)", key="mt_file")
        with tab_audio:
            st.caption("سجّل الاجتماع مباشرة أو ارفع تسجيلاً، وفَطِن يحوّله إلى نص ثم إلى محضر.")
            recorded = st.audio_input("سجّل الاجتماع", key="mt_rec")
            audio_file = st.file_uploader("أو ارفع تسجيلاً صوتياً", type=AUDIO_EXTS, key="mt_audio")
        make = st.button("📝 اصنع المحضر", key="mt_make", type="primary")
    if make:
        create_minutes(u, title, when, people_raw, notes, note_file, recorded or audio_file)

    if not meetings:
        html_block(
            '<div class="vita-card vita-empty"><div class="vita-empty-icon">🗂️</div>'
            '<div class="vita-section" style="justify-content:center">محضرك يظهر هنا</div>'
            '<div class="vita-muted">النقاط الرئيسية، والقرارات، وجدول المهام مع المسؤول والموعد، '
            "وتقدر تنزّله Word أو تشارك المهام كملف CSV.</div></div>"
        )
        return
    section_title("📋 آخر محضر")
    render_minutes(meetings[0])
    if len(meetings) > 1:
        section_title("🗂️ محاضرك السابقة")
        for m in meetings[1:]:
            with st.expander(f"📝 {m['title']} — {date_label(m['date'])}"):
                st.markdown(minutes_markdown(m))


# ==================================================================
# التشغيل الرئيسي
# ==================================================================
def main():
    st.set_page_config(
        page_title="فَطِن | مساعدك الدراسي الذكي",
        page_icon=page_icon(),
        layout="wide",
        initial_sidebar_state="expanded",
    )
    st.markdown(CSS, unsafe_allow_html=True)
    init_state()

    current = st.session_state.current_user
    if not current or current not in st.session_state.users:
        st.session_state.current_user = None
        render_login()
        show_flash()
        return

    pomo_tick()
    render_sidebar()
    show_flash()

    pages = {
        "chat": page_chat,
        "board": page_board,
        "sheets": page_sheets,
        "notebook": page_notebook,
        "meeting": page_meeting,
        "profile": page_profile,
    }
    pages.get(st.session_state.page, page_chat)()


if __name__ == "__main__":  # Streamlit يشغّل الملف بالاسم __main__
    main()
