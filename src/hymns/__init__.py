import argparse
import importlib.metadata
import io
import itertools
import pathlib

import httpx
import pymupdf
import qrcode.image.pure

from . import data
from .data.base import Hymn

revision = importlib.metadata.version("hymns")
pkg_meta = importlib.metadata.metadata("hymns")
src_repo = pkg_meta["Project-URL"].split(", ")[1]

# noinspection SpellCheckingInspection
cover_url = f"{data.h}/37/10/37108f66ca8411eeba3aeeeeac1ea51f5750182f/sacred_music.jpeg"

lang_choices = data.lang_map.keys()
size_choices = ["a4", "letter"]


class Args:
    lang: str = "eng"
    size: str = "letter"


def parse_args() -> Args:
    parser = argparse.ArgumentParser(
        description="Compile a single PDF containing all the hymns in the collection "
        '"Hymns for Home and Church".',
        epilog=f"Visit {src_repo} for more information.",
    )
    parser.add_argument(
        "-l",
        "--lang",
        default="eng",
        choices=lang_choices,
        help="language (default: eng)",
    )
    parser.add_argument(
        "-s",
        "--size",
        default="letter",
        choices=size_choices,
        help="paper size (default: letter)",
    )
    ns = Args()
    return parser.parse_args(namespace=ns)


def get_qr(text: str) -> io.BytesIO:
    qr = qrcode.make(text, image_factory=qrcode.image.pure.PyPNGImage)
    qr_stream = io.BytesIO()
    qr.save(qr_stream)
    return qr_stream


def build_pdf(language: str, paper_size: str) -> None:
    doc_data = data.lang_map.get(language, data.eng.doc_data)

    page_width, page_height = pymupdf.paper_size(paper_size)
    font = "times-roman"
    final = pymupdf.Document()

    # intro pages
    link_rect = pymupdf.Rect(
        page_width * 0.1, page_height * 0.8, page_width * 0.9, page_height * 0.9
    )
    qr_rect = pymupdf.Rect(
        page_width * 0.45,
        page_height * 0.85,
        page_width * 0.55,
        (page_height * 0.85) + (page_width * 0.1),
    )

    # cover page
    page = final.new_page(width=page_width, height=page_height)
    title_rect = (
        page_width * 0.1,
        page_height * 0.05,
        page_width * 0.9,
        page_height * 0.15,
    )
    page.insert_textbox(
        title_rect,
        doc_data.title,
        align=pymupdf.TEXT_ALIGN_CENTER,
        fontname=font,
        fontsize=doc_data.title_font_size(paper_size),
    )

    img_rect = (
        page_width * 0.1,
        page_width * 0.2,
        page_width * 0.9,
        (page_width * 0.9) + (page_width * 0.1),
    )
    cover = pathlib.Path(".local/cache/cover.jpg").resolve()
    if cover.exists():
        print(f"Using cache: {cover}")
    else:
        cover.parent.mkdir(parents=True, exist_ok=True)
        print(f"Downloading {cover_url}")
        print(f" -> {cover}")
        img_response = httpx.get(cover_url)
        cover.write_bytes(img_response.content)
    page.insert_image(img_rect, filename=cover)

    text = f"\n{doc_data.hymn_link_text}"
    page.insert_textbox(
        link_rect, text, fontname=font, fontsize=12, align=pymupdf.TEXT_ALIGN_CENTER
    )
    page.insert_link(
        {"from": link_rect, "kind": pymupdf.LINK_URI, "uri": doc_data.hymns_homepage}
    )

    page.insert_image(qr_rect, stream=get_qr(doc_data.hymns_homepage))

    # github link page
    page = final.new_page(width=page_width, height=page_height)
    text = f"\n{doc_data.rev_text} {revision}"
    page.insert_textbox(
        link_rect, text, fontname=font, fontsize=8, align=pymupdf.TEXT_ALIGN_CENTER
    )
    page.insert_link({"from": link_rect, "kind": pymupdf.LINK_URI, "uri": src_repo})

    page.insert_image(qr_rect, stream=get_qr(src_repo))

    # Prepare hymn PDFs and extract their names for the table of contents.
    hymn_pdfs: list[tuple[Hymn, pathlib.Path]] = []
    for hymn in doc_data.hymns:
        cache_target = pathlib.Path(
            f".local/cache/{doc_data.lang}/{hymn.number}.pdf"
        ).resolve()
        if cache_target.exists():
            print(f"Using cache: {cache_target}")
        else:
            url = hymn.pdf_url
            print(f"Downloading {url}")
            print(f" -> {cache_target}")
            response = httpx.get(url)
            cache_target.parent.mkdir(parents=True, exist_ok=True)
            cache_target.write_bytes(response.content)
        doc = pymupdf.Document(cache_target)
        hymn.name = hymn.extract_name(doc)
        doc.close()
        hymn_pdfs.append((hymn, cache_target))

    def hymn_sort_key(hymn: Hymn) -> str:
        return "".join(
            character for character in hymn.name.casefold() if character.isalnum()
        )

    sabbath_hymns = sorted(
        (hymn for hymn in doc_data.hymns if 1001 <= hymn.number <= 1078),
        key=hymn_sort_key,
    )
    easter_hymns = sorted(
        (hymn for hymn in doc_data.hymns if 1201 <= hymn.number <= 1212),
        key=hymn_sort_key,
    )
    contents_line_height = 14
    contents_top = page_height * 0.08
    contents_section_heading_space = 22
    contents_section_font_size = 16
    contents_section_gap = 8
    contents_font_size = 12
    contents_font = pymupdf.Font("tiro")
    section_font = pymupdf.Font("tiit")
    entry_descender = -contents_font.descender * contents_font_size
    contents_bottom = page_height * 0.05
    contents_last_baseline = page_height - contents_bottom - entry_descender

    def contents_rows_that_fit(first_baseline: float) -> int:
        return max(
            0,
            int((contents_last_baseline - first_baseline) // contents_line_height) + 1,
        )

    contents_pages: list[list[tuple[str, list[Hymn]]]] = []
    remaining_sabbath = sabbath_hymns
    remaining_easter = easter_hymns
    while remaining_sabbath:
        first_baseline = contents_top + contents_section_heading_space
        rows = contents_rows_that_fit(first_baseline)
        if not rows:
            raise ValueError("Contents entries do not fit on the page")
        hymns = remaining_sabbath[:rows]
        remaining_sabbath = remaining_sabbath[len(hymns) :]
        sections = [(doc_data.sabbath_section_title, hymns)]
        if not remaining_sabbath and remaining_easter:
            easter_baseline = (
                first_baseline
                + len(hymns) * contents_line_height
                + contents_section_gap
                + contents_section_heading_space
            )
            if len(remaining_easter) <= contents_rows_that_fit(easter_baseline):
                sections.append(
                    (doc_data.easter_christmas_section_title, remaining_easter)
                )
                remaining_easter = []
        contents_pages.append(sections)

    while remaining_easter:
        first_baseline = contents_top + contents_section_heading_space
        rows = contents_rows_that_fit(first_baseline)
        if not rows:
            raise ValueError("Contents entries do not fit on the page")
        hymns = remaining_easter[:rows]
        contents_pages.append([(doc_data.easter_christmas_section_title, hymns)])
        remaining_easter = remaining_easter[len(hymns) :]

    for sections in contents_pages:
        page = final.new_page(width=page_width, height=page_height)
        baseline = contents_top
        for section_title, hymns in sections:
            section_width = section_font.text_length(
                section_title, fontsize=contents_section_font_size
            )
            page.insert_text(
                ((page_width - section_width) / 2, baseline),
                section_title,
                fontsize=contents_section_font_size,
                fontname="times-italic",
            )
            baseline += contents_section_heading_space
            for hymn in hymns:
                number = str(hymn.number)
                hymn_title = hymn.name.replace("\u2019", "'")
                number_width = contents_font.text_length(
                    number, fontsize=contents_font_size
                )
                number_x = page_width * 0.9 - number_width
                title_x = page_width * 0.1
                title_width = contents_font.text_length(
                    hymn_title, fontsize=contents_font_size
                )
                page.insert_text(
                    (title_x, baseline),
                    hymn_title,
                    fontsize=contents_font_size,
                    fontname=font,
                )
                dot_width = contents_font.text_length(".", fontsize=contents_font_size)
                dot_start = title_x + title_width + 4
                dot_end = number_x - 4
                dot_count = max(0, int((dot_end - dot_start) // dot_width))
                if dot_count:
                    page.insert_text(
                        (dot_start, baseline),
                        "." * dot_count,
                        fontsize=contents_font_size,
                        fontname=font,
                    )
                page.insert_text(
                    (number_x, baseline),
                    number,
                    fontsize=contents_font_size,
                    fontname=font,
                )
                baseline += contents_line_height
            baseline += contents_section_gap

    if len(contents_pages) % 2:
        final.new_page(width=page_width, height=page_height)

    # hymn pages
    for hymn, cache_target in hymn_pdfs:
        doc = pymupdf.Document(cache_target)
        if hymn.blank_before:
            final.new_page(width=page_width, height=page_height)
        for page in doc:
            if isinstance(page.number, int) and page.number + 1 in hymn.excluded_pages:
                continue
            new_page = final.new_page(width=page_width, height=page_height)
            new_page.show_pdf_page(new_page.rect, doc, page.number)
            if page.number == 0:
                point = (
                    page_width * hymn.x(paper_size),
                    page_height * hymn.y(paper_size),
                )
                new_page.insert_text(
                    point, str(hymn.number), fontsize=20, fontname=font
                )
        doc.close()

    final.save(f"hymns-{doc_data.lang}-{paper_size}.pdf")
    final.close()


def gen_all() -> None:
    for lang, size in itertools.product(lang_choices, size_choices):
        print(f"Generating document for lang:{lang} and size:{size}")
        build_pdf(lang, size)


def main() -> None:
    args = parse_args()
    build_pdf(args.lang, args.size)


if __name__ == "__main__":
    main()
