import sys, os, re
from pathlib import Path
from datetime import datetime
from PIL import Image

# Supported image extensions
IMG_EXT = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"}

# Natural sort key
def natural_key(s: str):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r'(\d+)', s)]

# Collect image files from command-line args (files or directories)
def collect_images_from_args(args):
    files = []
    for arg in args:
        p = Path(arg)
        if p.is_dir():
            files += [f for f in p.iterdir() if f.suffix.lower() in IMG_EXT]
        elif p.is_file() and p.suffix.lower() in IMG_EXT:
            files.append(p)
    return sorted(set(files), key=lambda p: natural_key(p.name))

# Collect image files from user-specified folder
def collect_images_interactive():
    folder = input("Folder with pictures (empty = .): ").strip() or "."
    p = Path(folder)
    if not p.exists():
        print("Folder not found."); sys.exit(1)
    files = [f for f in p.iterdir() if f.suffix.lower() in IMG_EXT]
    return sorted(files, key=lambda p: natural_key(p.name))

# Convert images to a single PDF
def images_to_pdf(files, out_path):
    pages = []
    for f in files:
        im = Image.open(f)
        # Convert to RGB (PDF cannot save 'P'/'RGBA' directly)
        if im.mode in ("RGBA", "P"):
            im = im.convert("RGB")
        else:
            im = im.copy()
        pages.append(im)

    if not pages:
        print("No valid image files found..")
        return

    first, rest = pages[0], pages[1:]
    out_path.parent.mkdir(parents=True, exist_ok=True)
    first.save(out_path, save_all=True, append_images=rest)
    print(f"PDF created: {out_path}")

# Main function
def main():
    # Priority: selected files/folders via drag-and-drop - otherwise ask for folder
    files = collect_images_from_args(sys.argv[1:]) if len(sys.argv) > 1 else collect_images_interactive()
    if not files:
        print("No images found."); sys.exit(1)

    # Suggest name based on folder or first file
    base_name = files[0].parent.name or "images"
    ts = datetime.now().strftime("%Y-%m-%d_%H%M")
    out_name = f"{base_name}_{ts}.pdf"
    out = files[0].parent / out_name

    print(f"Number of images: {len(files)}")
    print("First 3:", ", ".join(f.name for f in files[:3]) + (" ..." if len(files) > 3 else ""))
    images_to_pdf(files, out)

if __name__ == "__main__":
    main()
# To run: python src/images_to_pdf.py [folder_or_image1 image2 ...]