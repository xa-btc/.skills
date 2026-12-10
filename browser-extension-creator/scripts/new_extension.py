"""Scaffold a local browser extension. Usage: new_extension.py DESTINATION XV"""
import argparse
from html import escape
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from fontTools.ttLib import TTFont
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.boundsPen import BoundsPen
from playwright.sync_api import sync_playwright

def create(project, letters):
    if not re.fullmatch("[A-Z]{2}", letters):
        raise ValueError("Use two uppercase letters for the icon.")
    if project.exists() and (not project.is_dir() or any(project.iterdir())):
        raise ValueError("Destination already contains project files.")
    project.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=project.parent) as temp:
        extension = Path(temp) / "extension"
        icons = extension / "icons"
        icons.mkdir(parents=True)
        shapes = []
        widths = []
        with TTFont(Path(os.environ["WINDIR"]) / "Fonts" / "arialbd.ttf") as font:
            glyphs = font.getGlyphSet()
            for char in letters:
                glyph = glyphs[font.getBestCmap()[ord(char)]]
                outline = SVGPathPen(glyphs)
                bounds = BoundsPen(glyphs)
                glyph.draw(outline)
                glyph.draw(bounds)
                left, bottom, right, top = bounds.bounds
                scale = 42 / (top - bottom)
                shapes.append((outline.getCommands(), left, bottom, scale))
                widths.append((right - left) * scale)
        x = (128 - sum(widths) - 2) / 2 + 2
        paths = []
        for (path, left, bottom, scale), width, color in zip(shapes, widths, ["#e8edf5", "#4f8ff7"]):
            paths.append(f'<path fill="{color}" transform="translate({x-left*scale:.3f} {85+bottom*scale:.3f}) scale({scale:.7f} {-scale:.7f})" d="{path}"/>')
            x += width + 2
        svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128"><defs><linearGradient id="tile" x2=".65" y2="1"><stop stop-color="#202d45"/><stop offset="1" stop-color="#101620"/></linearGradient></defs><rect x="5.5" y="5.5" width="117" height="117" rx="21" fill="url(#tile)" stroke="#4f8ff7" stroke-width="5"/>' + ''.join(paths) + '</svg>'
        (icons / (letters.lower()+'.svg')).write_text(svg, encoding="utf8")
        sizes = (16,32,48,128)
        with sync_playwright() as pw:
            brave = Path(os.environ["ProgramFiles"]) / "BraveSoftware/Brave-Browser/Application/brave.exe"
            browser = pw.chromium.launch(executable_path=str(brave))
            page = browser.new_page()
            for size in sizes:
                page.set_viewport_size(dict(width=size, height=size))
                page.set_content('<style>body{margin:0}svg{display:block;width:100vw;height:100vh}</style>'+svg)
                page.screenshot(path=str(icons/f"{size}.png"), omit_background=True)
            browser.close()
        assets = {str(n):f"icons/{n}.png" for n in sizes}
        manifest = {"manifest_version":3, "name":project.name, "version":"1.0.0", "icons":assets, "action":{"default_title":project.name, "default_icon":assets, "default_popup":"popup.html"}, "content_security_policy":{"extension_pages":"default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'none'; object-src 'none'; base-uri 'none'"}}
        (extension/"manifest.json").write_text(json.dumps(manifest,indent=2)+"\n",encoding="utf8")
        (extension/"style.css").write_text(
            ":root{color-scheme:dark;background:#131c2b;color:#edf3ff;font:14px/1.4 'Segoe UI',sans-serif}\n"
            "body{min-width:260px;margin:0;padding:16px}h1{margin:0;font-size:20px}button,input,select{font:inherit;accent-color:#91baff}\n",
            encoding="utf8")
        name = escape(project.name)
        (extension/"popup.html").write_text(f'<!doctype html><html lang="en"><meta charset="utf-8"><title>{name}</title><link rel="stylesheet" href="style.css"><h1>{name}</h1></html>\n',encoding="utf8")
        project.mkdir(exist_ok=True)
        extension.rename(project/"extension")
        print(project/"extension")

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination",type=Path)
    parser.add_argument("letters")
    args=parser.parse_args()
    create(args.destination.resolve(),args.letters)
