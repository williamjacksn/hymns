import dataclasses

import pymupdf

h = "https://assets.churchofjesuschrist.org"


class DefaultOffsets:
    @staticmethod
    def x(num_on_left: bool, paper_size: str) -> float:
        if paper_size == "a4":
            if num_on_left:
                return 0.075
            else:
                return 0.857
        else:
            if num_on_left:
                return 0.11
            else:
                return 0.82

    @staticmethod
    def y(paper_size: str) -> float:
        return 0.067


@dataclasses.dataclass
class Hymn:
    number: int
    asset_path: str
    num_on_left: bool = True
    blank_before: bool = False
    excluded_pages: list[int] = dataclasses.field(default_factory=list)
    offsets: dict[str, tuple[float, float]] = dataclasses.field(default_factory=dict)
    name: str = ""

    @property
    def pdf_url(self) -> str:
        return f"{h}/{self.asset_path}"

    def extract_name(self, pdf: pymupdf.Document) -> str:
        page = pdf[0]
        candidates: list[tuple[float, str]] = []
        for block in page.get_text("dict")["blocks"]:
            for line in block.get("lines", []):
                spans = line["spans"]
                text = "".join(span["text"] for span in spans).strip()
                if any(
                    span["size"] >= 12
                    and any(character.isalpha() for character in span["text"])
                    for span in spans
                ) and any(
                    len(
                        {
                            character.casefold()
                            for character in word
                            if character.isalpha()
                        }
                    )
                    > 1
                    for word in text.split()
                ):
                    candidates.append((max(span["size"] for span in spans), text))
        if not candidates:
            raise ValueError(f"Unable to extract name for hymn {self.number}")
        return max(candidates, key=lambda candidate: candidate[0])[1]

    def x(self, paper_size: str = "letter") -> float:
        if paper_size in self.offsets:
            return self.offsets[paper_size][0]
        else:
            return DefaultOffsets.x(self.num_on_left, paper_size)

    def y(self, paper_size: str = "letter") -> float:
        if paper_size in self.offsets:
            return self.offsets[paper_size][1]
        else:
            return DefaultOffsets.y(paper_size)


@dataclasses.dataclass
class DocData:
    hymns: list[Hymn]
    title: str = "Hymns for Home and Church"
    t_font_size: dict[str, int] = dataclasses.field(default_factory=dict)
    hymn_link_text: str = "Scan this code to access these hymns digitally"
    rev_text: str = "Revision"
    lang: str = "eng"
    sabbath_section_title: str = "Sabbath and Weekday"
    easter_christmas_section_title: str = "Easter and Christmas"

    @property
    def hymns_homepage(self) -> str:
        return f"https://www.churchofjesuschrist.org/media/music/collections/hymns-for-home-and-church?lang={self.lang}"

    def title_font_size(self, paper_size: str) -> int:
        if paper_size in self.t_font_size:
            return self.t_font_size[paper_size]
        if paper_size == "a4":
            return 40
        return 41
