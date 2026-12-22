#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ربات تلگرام تعیین اقلیم نزدیک‌ترین شهر (مبحث ۱۹)
نسخه مقاوم‌تر با پیام پیشرفت
"""

import json
import time
from pathlib import Path
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes
from geopy.geocoders import Nominatim
from geopy.extra.rate_limiter import RateLimiter
from geopy.distance import geodesic
import requests

import os
BOT_TOKEN = os.getenv("BOT_TOKEN")

CITIES_FILE = Path(__file__).parent / "cities.json"
CACHE_FILE = Path(__file__).parent / "coords_cache.json"

def load_cities():
    with open(CITIES_FILE, encoding="utf-8") as f:
        return json.load(f)

cities_data = load_cities()

def load_cache():
    if CACHE_FILE.exists():
        try:
            with open(CACHE_FILE, encoding="utf-8") as f:
                return json.load(f)
        except:
            return {}
    return {}

def save_cache(c):
    with open(CACHE_FILE, "w", encoding="utf-8") as f:
        json.dump(c, f, ensure_ascii=False, indent=2)

cache = load_cache()
geolocator = Nominatim(user_agent="ClimateTelegramBot/2.0", timeout=10)
geocode = RateLimiter(geolocator.geocode, min_delay_seconds=1.1)

def get_location_info(name: str):
    key = f"{name}|ایران"
    if key in cache and cache[key]:
        data = cache[key]
        if isinstance(data, dict):
            return data.get("coords"), data.get("province", "نامشخص")
        return tuple(data), "نامشخص"

    queries = [f"{name}, ایران", f"{name}, Iran"]
    for q in queries:
        try:
            loc = geocode(q, addressdetails=True, language="fa")
            if loc:
                coords = (round(loc.latitude, 6), round(loc.longitude, 6))
                address = loc.raw.get("address", {})
                province = (
                    address.get("state") or
                    address.get("province") or
                    address.get("county") or
                    "نامشخص"
                )
                result = {"coords": coords, "province": province}
                cache[key] = result
                save_cache(cache)
                return coords, province
        except Exception:
            time.sleep(0.6)

    cache[key] = None
    save_cache(cache)
    return None, "نامشخص"

def get_coords(name: str):
    coords, _ = get_location_info(name)
    return coords

def haversine(lat1, lon1, lat2, lon2):
    try:
        return geodesic((lat1, lon1), (lat2, lon2)).kilometers
    except:
        return 9999

def road_dist(lat1, lon1, lat2, lon2):
    try:
        url = f"https://router.project-osrm.org/route/v1/driving/{lon1},{lat1};{lon2},{lat2}?overview=false"
        r = requests.get(url, timeout=6)
        if r.status_code == 200:
            data = r.json()
            if data.get("code") == "Ok":
                return round(data["routes"][0]["distance"] / 1000, 1)
    except:
        pass
    return None

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "سلام! 🌡\n"
        "ربات تعیین اقلیم نزدیک‌ترین شهر (مبحث ۱۹)\n\n"
        "فقط نام یک شهر در ایران را بفرست.\n"
        "مثال: اصفهان یا یزد یا باباحیدر\n\n"
        "نکته: بار اول ممکن است کمی طول بکشد."
    )

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    city_name = update.message.text.strip()
    if not city_name:
        return

    msg = await update.message.reply_text(f"در حال جستجوی «{city_name}»... ⏳\n(بار اول ممکن است ۱ تا ۳ دقیقه طول بکشد)")

    try:
        coords, province = get_location_info(city_name)
        if not coords:
            await msg.edit_text(f"شهر «{city_name}» پیدا نشد.\nنام را دقیق‌تر یا با استان وارد کنید.")
            return

        lat, lon = coords
        province_text = f"در استان {province}" if province != "نامشخص" else ""

        # بررسی تطابق دقیق
        exact = None
        for c in cities_data:
            if c["name"].strip() == city_name.strip() or city_name.strip() in c["name"] or c["name"] in city_name.strip():
                cc = get_coords(c["name"])
                if cc and haversine(lat, lon, cc[0], cc[1]) < 25:
                    exact = c
                    break

        if exact:
            text = (
                f"✅ این شهر در جدول مبحث ۱۹ وجود دارد\n\n"
                f"شهر: {exact['name']} {province_text}\n"
                f"نیاز غالب: {exact['need']}\n"
                f"درجه انرژی: {exact['degree']}\n\n"
                f"مختصات: {lat:.5f}, {lon:.5f}"
            )
            await msg.edit_text(text)
            return

        await msg.edit_text("مختصات پیدا شد. در حال مقایسه با شهرهای جدول... ⏳")

        results = []
        for c in cities_data:
            cc = get_coords(c["name"])
            if not cc:
                continue
            d = haversine(lat, lon, cc[0], cc[1])
            results.append((d, c, cc))

        if not results:
            await msg.edit_text("هیچ شهری با مختصات معتبر پیدا نشد.")
            return

        results.sort(key=lambda x: x[0])
        closest_dist, closest, _ = results[0]

        await msg.edit_text("در حال محاسبه فاصله جاده‌ای... ⏳")

        road_best = None
        road_dist_val = None
        for d, c, cc in results[:4]:
            rd = road_dist(lat, lon, cc[0], cc[1])
            if rd and (road_best is None or rd < road_dist_val):
                road_best = c
                road_dist_val = rd

        lines = [
            f"📍 شهر جستجو شده: {city_name} {province_text}",
            f"مختصات: {lat:.5f}, {lon:.5f}\n",
            "✈️ فاصله هوایی (خط مستقیم):",
            f"نزدیک‌ترین شهر جدول: {closest['name']}",
            f"فاصله هوایی: {closest_dist:.1f} کیلومتر",
            f"نیاز غالب: {closest['need']}",
            f"درجه انرژی: {closest['degree']}\n",
        ]

        if road_best:
            lines += [
                "🛣 فاصله جاده‌ای (مسیر واقعی):",
                f"نزدیک‌ترین شهر از نظر جاده: {road_best['name']}",
                f"فاصله جاده‌ای: {road_dist_val:.1f} کیلومتر",
                f"نیاز غالب: {road_best['need']}",
                f"درجه انرژی: {road_best['degree']}\n",
            ]
        else:
            lines.append("🛣 محاسبه فاصله جاده‌ای ممکن نشد.\n")

        lines.append("📌 ۵ شهر نزدیک بعدی (هوایی):")
        for i, (d, c, _) in enumerate(results[1:6], 1):
            lines.append(f"{i}. {c['name']} → {d:.1f} km | {c['need']} / {c['degree']}")

        await msg.edit_text("\n".join(lines))

    except Exception as e:
        await msg.edit_text(f"خطا رخ داد: {str(e)}\nلطفاً دوباره امتحان کنید.")

def main():
    if "توکن_خودت" in BOT_TOKEN:
        print("خطا: لطفاً توکن ربات را در فایل قرار دهید.")
        return

    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    print("ربات در حال اجرا است...")
    app.run_polling()

if __name__ == "__main__":
    main()
