"""Runs on GitHub: checks real photo lookups and writes previews/ (contact sheet + sample thumbnail) back to the repo."""
import os
from PIL import Image, ImageDraw
from . import photos, thumbnail
from .render import font

PLAYERS = [("Carlsen, Magnus", "1503014"), ("Nakamura, Hikaru", "2016192"), ("Caruana, Fabiano", "2020009"),
           ("Praggnanandhaa R", "25059530"), ("Erigaisi Arjun", "35093990"), ("Abdusattorov, Nodirbek", "14204118"),
           ("Ding, Liren", "8603677"), ("Firouzja, Alireza", "12573981"), ("Anand, Viswanathan", "5000017"),
           ("Vidit, Santosh Gujrathi", "5029465"), ("Gukesh D", "46616543"), ("Sindarov, Javokhir", "14205483"),
           ("Somebody, Unknown", None)]


def main():
    os.makedirs("previews", exist_ok=True)
    tiles = []
    for name, fid in PLAYERS:
        res = photos.get_photo(name, fid)
        print(f"::notice title={name}::{('FOUND  ' + res[1]) if res else 'no photo found'}")
        tiles.append((name, res[0] if res else None))
    cols, T = 5, 280
    rows = (len(tiles) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * T, rows * (T + 30)), (20, 22, 28)); d = ImageDraw.Draw(sheet)
    for i, (name, im) in enumerate(tiles):
        x, y = (i % cols) * T, (i // cols) * (T + 30)
        if im is not None:
            sheet.paste(im.resize((T - 6, T - 6)), (x + 3, y + 3))
        else:
            d.rectangle([x + 3, y + 3, x + T - 3, y + T - 3], fill=(40, 44, 52)); d.text((x + T // 2, y + T // 2), "no photo", font=font(24), fill=(150, 155, 165), anchor="mm")
        d.text((x + 6, y + T + 4), name.split(",")[0][:26], font=font(18, True), fill=(240, 240, 240))
    sheet.save("previews/photos_contact.jpg", quality=88)
    st = {"white": "Carlsen, Magnus", "black": "Nakamura, Hikaru", "welo": 2840, "belo": 2800, "wfide": "1503014", "bfide": "2016192"}
    thumbnail.make_thumbnail(st, "Speed Chess Championship 2026", "Final", "previews/thumb_carlsen_nakamura.jpg")
    print("::notice title=credits::" + " | ".join(thumbnail.CREDITS))


main()
