"""Compare OCR configurations on a scanned procurement table."""

import time
from pathlib import Path

import pymupdf
import pytesseract

from PIL import Image


PROJECT_ROOT = Path(__file__).resolve().parent.parent


def main():

    path = (
        PROJECT_ROOT
        / "data"
        / "FA460026Q0077"
        / "attachments"
        / "Combined Synopsis and Solicitation - FA460026Q00770002.pdf"
    )

    output_dir = PROJECT_ROOT / ".cache" / "ocr_diagnostic"

    output_dir.mkdir(parents=True, exist_ok=True)

    configurations = [
        (250, 3),
        (300, 6),
        (300, 11),
        (350, 11),
    ]

    with pymupdf.open(path) as document:

        # Physical PDF page 6.
        page = document[5]

        for dpi, psm in configurations:

            start = time.perf_counter()

            pixmap = page.get_pixmap(
                dpi=dpi,
                colorspace=pymupdf.csGRAY,
                alpha=False,
            )

            with Image.frombytes(
                "L",
                (pixmap.width, pixmap.height),
                pixmap.samples,
            ) as image:

                text = pytesseract.image_to_string(
                    image,
                    lang="eng",
                    config=f"--psm {psm}",
                    timeout=120,
                )

            elapsed = time.perf_counter() - start

            output_path = (
                output_dir
                / f"page6_dpi{dpi}_psm{psm}.txt"
            )

            output_path.write_text(
                text,
                encoding="utf-8",
            )

            print("\n" + "=" * 60)

            print(f"DPI: {dpi} | PSM: {psm}")

            print(f"Elapsed: {elapsed:.2f} seconds")

            print(f"Characters: {len(text)}")

            print("=" * 60)

            print(text)

            print(f"Saved: {output_path}")


if __name__ == "__main__":
    main()